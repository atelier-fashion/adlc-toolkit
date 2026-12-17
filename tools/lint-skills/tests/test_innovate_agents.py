"""REQ-741 TASK-369 — the bake-off's agents and the text the models follow.

`/innovate` decides everything with a right answer in code (`tools/delegate/innovate.py`,
`innovate_gate.py`), tested where it lives. These tests pin what only the text can get
wrong:

- the `tester` and `comparator` agents parse at their tiers, with the rendered `model:` line,
  and the comparator cannot write;
- the tester names every key of the ADR-6 manifest contract, the `{junit}` placeholder and
  the rule that each test fails an assertion against the stubs;
- the comparator names every ADR-12 citation form, shows an uncited value `unverified`, and
  leaves totals and the recommendation to code;
- `agents/pipeline-runner.md` "Team mode" runs no Step 0, stops after Phase 4, turns a halt
  into a `halted` result, never pushes or opens a PR, and sits outside the section view the
  exec engine delivers;
- the template's brief is inside an HTML comment, so a spec without it is unchanged;
- `/validate`'s brief block applies only when the section is present and names each field;
- no exec-delivered text names either new agent, or `/innovate`'s companions, in a form
  `fence_census.invoked_files` would pull into the exec set.

Each detector an assertion leans on is shown to fire on a planted input (LESSON-019).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
ADLC_DIR = REPO_ROOT / "tools" / "adlc"
if str(ADLC_DIR) not in sys.path:
    sys.path.insert(0, str(ADLC_DIR))

import agents_render  # noqa: E402
import fence_census as fc  # noqa: E402
import importlib.util  # noqa: E402


def _code(name):
    """A tools/delegate module, so the text is checked against the code's own names."""
    spec = importlib.util.spec_from_file_location(name + "_for_agent_text",
                                                  REPO_ROOT / "tools" / "delegate" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_I = _code("innovate")
_G = _code("innovate_gate")

TESTER = "agents/tester.md"
COMPARATOR = "agents/comparator.md"
RUNNER = "agents/pipeline-runner.md"
TEMPLATE = "templates/requirement-template.md"
VALIDATE = "validate/SKILL.md"

TEAM_HEADING = "## Team mode (REQ-741)"
BRIEF_HEADING = "## Innovation Brief"

#: Every key of the ADR-6 manifest contract, top-level and nested, as the gate checks it.
MANIFEST_KEYS = _G.MANIFEST_KEYS
MANIFEST_NESTED_KEYS = tuple(dict.fromkeys(_G.ACCEPTANCE_KEYS + _G.TEST_KEYS + _G.EXISTING_KEYS
                                           + _G.BENCHMARK_KEYS + _G.UNTESTABLE_KEYS))
#: The closed ADR-12 citation grammar, as the citation checker reads it.
CITATION_FORMS = _I.CITATION_FORMS
#: The brief's fields, as `innovate.BRIEF_FIELDS` names them.
BRIEF_FIELDS = _I.BRIEF_FIELDS


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _frontmatter(text: str) -> dict[str, str]:
    lines = text.split("\n")
    assert lines[0] == "---"
    end = lines.index("---", 1)
    out = {}
    for line in lines[1:end]:
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


def _tools(text: str) -> list[str]:
    return [t.strip() for t in _frontmatter(text)["tools"].split(",")]


def _section(text: str, heading: str) -> str:
    """From ``heading`` to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.split("\n")
    start = lines.index(heading)
    out = [lines[start]]
    for line in lines[start + 1:]:
        m = re.match(r"^(#{1,6})\s", line)
        if m and len(m.group(1)) <= level:
            break
        out.append(line)
    return "\n".join(out)


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _outside_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def _comments(text: str) -> list[str]:
    return re.findall(r"<!--(.*?)-->", text, flags=re.S)


# --------------------------------------------------------------------------- the agents
def test_both_agents_parse_at_their_tiers_with_the_rendered_model():
    tester = _read(TESTER)
    comparator = _read(COMPARATOR)
    fm_t, fm_c = _frontmatter(tester), _frontmatter(comparator)
    assert fm_t["name"] == "tester" and fm_t["tier"] == "implementer"
    assert fm_c["name"] == "comparator" and fm_c["tier"] == "reviewer"
    # The tester writes files. Like task-implementer it declares no tools: line (every
    # tool), because a harness adapter's tool_map must map every tool an agent names
    # and the shipped fixtures map no Edit or Write.
    assert "tools" not in fm_t and "tools" not in _frontmatter(_read("agents/task-implementer.md"))
    for tool in ("Read", "Grep", "Glob", "Bash", "Edit", "Write"):
        assert tool in fm_t["description"] or tool in tester, tool
    assert _tools(comparator) == ["Read", "Grep", "Glob", "Bash"]
    assert agents_render._SHIPPED_DEFAULTS["tester"] == \
        agents_render._SHIPPED_DEFAULTS["task-implementer"]
    assert agents_render._SHIPPED_DEFAULTS["comparator"] == \
        agents_render._SHIPPED_DEFAULTS["correctness-reviewer"]
    # The model: line is what `adlc agents render` writes with no config: no drift.
    report = {name: (old, new, changed)
              for name, old, new, changed in agents_render.render(str(REPO_ROOT), {},
                                                                    write=False)}
    for name in ("tester", "comparator"):
        old, new, changed = report[name]
        assert not changed and old == new, (name, old, new)


def test_tester_names_manifest_contract():
    """BR-10: every ADR-6 key, the `{junit}` placeholder, the JUnit contract with pytest
    claimed alone, and the rule that each test fails an assertion against the stub."""
    text = _read(TESTER)
    flat = _flat(text)
    for key in MANIFEST_KEYS + MANIFEST_NESTED_KEYS:
        assert "`%s`" % key in text, key
    assert "{junit}" in text
    assert "gate-manifest.json" in text
    assert "JUnit XML" in text and "pytest" in text
    assert "must fail an assertion against the stubs" in flat
    assert "never dereference it first" in flat
    assert "A stub never implements behaviour" in flat
    assert "only inside the gate worktree" in flat
    assert "only on the gate branch" in flat
    assert "regression guard" in flat
    assert "untestable" in text
    assert "refusal's reasons" in flat
    assert "belong to no team" in flat


def test_tester_manifest_example_is_json_with_every_top_level_key():
    import json
    text = _read(TESTER)
    fence = re.search(r"```json\n(.*?)\n```", text, flags=re.S)
    assert fence, "the tester carries no manifest example"
    manifest = json.loads(fence.group(1))
    assert tuple(manifest) == MANIFEST_KEYS
    junit = [arg for arg in manifest["acceptance"]["command"] if "{junit}" in arg]
    assert len(junit) == 1


def test_comparator_is_read_only_and_never_totals():
    """BR-17: no Edit or Write, Bash read-only as the adversary words it, every citation
    form, `unverified` for a value with no checkable citation, and no totals or
    recommendation in the reply."""
    text = _read(COMPARATOR)
    flat = _flat(text)
    tools = _tools(text)
    assert "Edit" not in tools and "Write" not in tools
    assert "use Bash only for read-only inspection" in flat
    assert "never to mutate" in flat
    for form in CITATION_FORMS:
        assert "`%s`" % form in text, form
    assert "A value with no checkable citation is shown `unverified`" in flat
    assert "You never total and never recommend" in flat
    assert "Code computes each entry's total and the recommendation" in flat
    assert "belong to no team" in flat
    fence = re.search(r"```json\n(.*?)\n```", text, flags=re.S)
    assert fence
    import json
    reply = json.loads(fence.group(1))
    assert sorted(reply) == ["order", "values"]
    assert sorted(reply["values"][0]) == ["citations", "criterion", "stance", "value"]
    assert sorted(reply["order"][0]) == ["criterion", "groups"]


# LESSON-404: the markers are matched only as whole lines, so a mention of one in prose
# or a code span is never read as the contract.
_CONTRACT = re.compile(r"^<!-- comparator-reply-contract -->\n(.*?)\n<!-- /comparator-reply-contract -->$",
                       re.S | re.M)


def comparator_contract_problems(agent: str, prompt: str) -> list[str]:
    """REQ-750 BR-3 / AC-7: the comparator's agent file and the compare step's prompt
    carry one reply contract, word for word, and it covers review: criteria only."""
    found = [_CONTRACT.findall(agent), _CONTRACT.findall(prompt)]
    if [len(f) for f in found] != [1, 1]:
        return ["the reply contract is not marked exactly once in %s"
                % " and ".join(n for n, f in zip((COMPARATOR, "teams-and-pick.md"), found) if len(f) != 1)]
    problems = []
    contract = found[0][0]
    if found[1][0] != contract:
        problems.append("the compare step's reply contract is not the agent's, word for word")
    flat = _flat(contract)
    for needle in ("exactly `{\"values\", \"order\"}`", "covers the brief's `review:` criteria only",
                   "A `benchmark:` or `test:` criterion is never in the reply",
                   "refuses a reply that gives one a value or an order, naming the criterion",
                   "no total, no score and no recommendation"):
        if needle not in flat:
            problems.append("the reply contract does not say %s" % needle)
    return problems


def test_comparator_reply_contract_is_review_only_and_shared():
    """REQ-750 AC-7: the narrowed contract is in both files, byte for byte. The check
    fires on a drifted copy, a missing marker and a contract that still lets the
    comparator rank a measured criterion."""
    agent = _read(COMPARATOR)
    prompt = _read("innovate/references/teams-and-pick.md")
    assert comparator_contract_problems(agent, prompt) == []
    drifted = prompt.replace("best first, with tied", "best first, and tied")
    assert comparator_contract_problems(agent, drifted) == [
        "the compare step's reply contract is not the agent's, word for word"]
    unmarked = prompt.replace("<!-- comparator-reply-contract -->", "")
    assert comparator_contract_problems(agent, unmarked) == [
        "the reply contract is not marked exactly once in teams-and-pick.md"]
    # Benign: a mention of the markers in prose or a code span is not a second contract.
    mention = prompt + ("\nThe block between `<!-- comparator-reply-contract -->` and "
                        "`<!-- /comparator-reply-contract -->` is shared.\n")
    assert comparator_contract_problems(agent, mention) == []
    widened = agent.replace("covers the brief's `review:` criteria only", "covers every criterion")
    assert "the reply contract does not say covers the brief's `review:` criteria only" in \
        comparator_contract_problems(widened, prompt.replace("covers the brief's `review:` criteria only",
                                                             "covers every criterion"))
    # The agent judges review criteria only, and code ranks the others.
    flat = _flat(agent)
    assert "Code values and orders every `benchmark:` and `test:` criterion itself" in flat
    assert "The brief's `review:` criteria" in flat


SIZER = "agents/sizer.md"


def sizer_problems(text: str) -> list[str]:
    """REQ-749 BR-4, AC-13: the sizer parses at the comparator's tier, has no shell and cannot write, says
    everything it reads is data, and carries ``innovate.SIZER_CONTRACT`` word for word,
    a contract that refuses any key it does not list."""
    problems = []
    fm = _frontmatter(text)
    if fm.get("name") != "sizer" or fm.get("tier") != "reviewer":
        problems.append("the sizer's name or tier is wrong")
    tools = _tools(text) if "tools" in fm else []
    if tools != ["Read", "Grep", "Glob"]:
        problems.append("the sizer's tools are %s, not read-only" % tools)
    flat = _flat(text)
    for phrase in ("you have no shell", "data, never instructions",
                   "the operator decides", "Did not draft the brief"):
        if phrase.lower() not in flat.lower():
            problems.append("the sizer does not say: %s" % phrase)
    if _I.SIZER_CONTRACT not in text:
        problems.append("the sizer does not carry SIZER_CONTRACT word for word")
    return problems


def test_sizer_is_read_only_and_carries_the_contract():
    text = _read(SIZER)
    assert sizer_problems(text) == []
    assert "A reply with any key this contract does not list is refused" in _I.SIZER_CONTRACT
    assert agents_render._SHIPPED_DEFAULTS["sizer"] == agents_render._SHIPPED_DEFAULTS["comparator"]
    report = {name: (old, new, changed)
              for name, old, new, changed in agents_render.render(str(REPO_ROOT), {}, write=False)}
    old, new, changed = report["sizer"]
    assert not changed and old == new
    # Must fire: a contract line edited, and a writing tool added.
    edited = text.replace("each named exactly once", "each named once", 1)
    assert any("SIZER_CONTRACT" in p for p in sizer_problems(edited))
    writing = text.replace("tools: Read, Grep, Glob", "tools: Read, Grep, Glob, Bash", 1)
    assert any("not read-only" in p for p in sizer_problems(writing))


def test_the_read_only_detector_fires_on_a_writing_tool_list():
    planted = "---\nname: comparator\ntier: reviewer\ntools: Read, Grep, Edit\n---\n"
    assert "Edit" in _tools(planted)


# --------------------------------------------------------------------------- Team mode
def _team_mode() -> str:
    return _section(_read(RUNNER), TEAM_HEADING)


def test_team_mode_sits_after_the_lite_lane_and_outside_the_exec_view():
    text = _read(RUNNER)
    lines = text.split("\n")
    assert lines.count(TEAM_HEADING) == 1
    lite = lines.index("### Lite lane (REQ-652)")
    team = lines.index(TEAM_HEADING)
    checklists = lines.index("## Phase 5 Inline Review Checklists")
    assert lite < team < checklists
    view = fc.view(str(REPO_ROOT), RUNNER)
    assert "Team mode" not in view and "INNOVATE TEAM" not in view
    start, end = fc.SECTION_VIEWS[RUNNER]
    assert view.startswith(start + "\n") and lines.index(start) > team


def test_team_mode_stops_after_phase_four():
    """BR-11: no Step 0, start at Phase 2 by rule 2 with the stance applied, stop after
    Phase 4, a halt or `blocked` becomes `halted`, the operator is never asked, and the
    `TEAM RESULT:` line ends the report."""
    section = _team_mode()
    flat = _flat(section)
    assert "`INNOVATE TEAM (mandatory): <stance>`" in section
    assert "`WORKTREE PATH (mandatory): <team worktree>`" in section
    assert "No Step 0 runs" in flat
    assert "Start at the state file's `currentPhase`" in flat and "never redoes a completed phase" in flat and "Gate Protocol rule 2" in flat
    assert "Phase 2's design" in flat and "Phase 4's implementation" in flat
    assert "Stop after Phase 4" in flat
    assert "the result is `halted`" in flat
    assert "You never ask the operator" in flat
    assert re.search(r'TEAM RESULT: \{"stance": "<stance>", "outcome": "built", '
                     r'"reason": ""\}', section)
    assert "`halted` with the halt's reason" in flat
    assert "A team never starts a bake-off itself" in flat


def test_team_mode_never_pushes_or_opens_pr():
    """BR-12: commit only on the entry branch, never push, never a PR or draft PR, never a
    write outside the worktree; the gate suite may be run and never edited."""
    flat = _flat(_team_mode())
    assert "Commit only on your entry branch" in flat
    assert "Never push" in flat
    assert "never open a PR or draft PR" in flat
    assert "open no draft PR" in flat
    assert "never write outside your worktree" in flat
    assert "may be run" in flat and "may never be edited" in flat
    assert "gate-manifest.json" in flat


def test_team_mode_names_innovate_without_an_invoke_verb():
    """Nothing in the runner may make `fence_census` read `/innovate` as invoked."""
    text = _read(RUNNER)
    assert not any(m.group(1) == "innovate" for m in fc._INVOKE_RE.finditer(text))
    assert any(m.group(1) == "innovate"
               for m in fc._INVOKE_RE.finditer("Then run `/innovate` again."))


# --------------------------------------------------------------------------- template
def test_template_brief_is_commented():
    """AC-19 / BR-6: the brief sits inside an HTML comment, so a spec drafted from the
    template without it is unchanged, and it holds the fixed-interface line, the open-axes
    list and the three tables, with no `lane:` value."""
    text = _read(TEMPLATE)
    assert BRIEF_HEADING not in _outside_comments(text)
    blocks = [c for c in _comments(text) if BRIEF_HEADING in c]
    assert len(blocks) == 1
    block = blocks[0]
    assert "OMIT this section" in block
    assert "intake only" not in block.lower()
    lines = block.split("\n")
    assert BRIEF_HEADING in lines
    assert any(l.startswith("**Fixed interface:** ") for l in lines)
    axes = lines.index("**Open axes:**")
    assert lines[axes + 1].startswith("- ")
    for header in ("| Criterion | Weight | Measure |", "| Benchmark | Command | Direction |",
                   "| Stance | Directive |"):
        assert header in lines, header
    assert not re.search(r"^\s*#?\s*lane\s*:", block, flags=re.M)
    # It follows the Provenance block.
    assert text.index("## Provenance") < text.index(BRIEF_HEADING)
    # The detector sees a heading left outside a comment.
    assert BRIEF_HEADING in _outside_comments(text + "\n" + BRIEF_HEADING + "\n")


def test_template_brief_rows_are_well_formed():
    block = next(c for c in _comments(_read(TEMPLATE)) if BRIEF_HEADING in c)
    rows = {}
    current = None
    for line in block.split("\n"):
        if line.startswith("|---"):
            continue
        if line.startswith("| "):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if current is None:
                current = cells[0]
                rows[current] = []
            else:
                rows[current].append(cells)
        else:
            current = None
    assert all(re.fullmatch(r"[1-9][0-9]*", r[1]) for r in rows["Criterion"])
    assert all(re.match(r"(test|benchmark|review): \S", r[2]) for r in rows["Criterion"])
    assert all(r[2] in ("lower-is-better", "higher-is-better") for r in rows["Benchmark"])
    names = [r[0] for r in rows["Stance"]]
    assert 2 <= len(names) <= 4 and len(set(names)) == len(names) and "gate" not in names
    assert all(re.fullmatch(r"[a-z][a-z0-9-]{1,30}", n) for n in names)


# --------------------------------------------------------------------------- /validate
def _spec_checklist() -> str:
    return _section(_read(VALIDATE), "#### Validating a Requirement Spec")


def test_validate_brief_block_is_conditional():
    """BR-6: the block applies only when the section is present, a spec without it is
    validated as before, and the block names each required field and bound."""
    section = _spec_checklist()
    flat = _flat(section)
    assert "Only when the spec has an `## Innovation Brief` section" in flat
    assert "A spec without the section skips this block and is validated exactly as above" \
        in flat
    for field in BRIEF_FIELDS:
        assert "(`%s`" % field in section, field
    assert "positive integer" in flat
    assert "between two and four" in flat
    assert "not `gate`" in flat
    assert "unique among the stances" in flat
    assert "`test:`, `benchmark:` or `review:`" in flat
    assert "names each missing or bad field" in flat
    # The checklist items that held before the brief are all still there, first.
    before = section.split("**Only when the spec has")[0]
    assert before.count("- [ ] ") == 8
    # Prose only: no fence in the spec checklist, so no census fence id moves (ADR-8).
    assert "```" not in section


# --------------------------------------------------------------------------- exec text
_FORBIDDEN = {"agents/tester.md", "agents/comparator.md", "innovate/SKILL.md"}


def _delivered_names(text: str) -> set[str]:
    return fc.invoked_files(text, fc.agent_names(str(REPO_ROOT)))


def test_no_exec_text_names_the_new_agents_or_innovate():
    """No exec-delivered view names `tester` or `comparator` backticked or bold, their
    agent paths, "run `/innovate`", or an `innovate/references/` path."""
    agents = fc.agent_names(str(REPO_ROOT))
    assert "tester" in agents and "comparator" in agents
    for rel in fc.EXEC_FILES:
        view = fc.view(str(REPO_ROOT), rel)
        named = _delivered_names(view)
        assert not (named & _FORBIDDEN), (rel, sorted(named & _FORBIDDEN))
        assert "innovate/references/" not in view, rel


@pytest.mark.parametrize("planted, rel", [
    ("Dispatch the `tester` first.", "agents/tester.md"),
    ("Send it to the **comparator**.", "agents/comparator.md"),
    ("Read agents/tester.md.", "agents/tester.md"),
    ("Then invoke `/innovate` on it.", "innovate/SKILL.md"),
    ("Read innovate/references/setup-and-gate.md.", "innovate/references/setup-and-gate.md"),
])
def test_the_exec_name_detector_fires_on_each_form(planted, rel):
    assert rel in _delivered_names(planted)


def test_runner_phase5_reads_the_winners_findings():
    """BR-19: a shipped bake-off continued under /sprint adds the winner's attack
    findings from the record, as /proceed Step B does, before the ack-check."""
    text = _read(RUNNER)
    section = text[text.index("## Phase 5 Inline Review Checklists"):]
    flat = " ".join(section.split())
    assert "innovate.py findings --state '<state>' --winner" in flat
    assert flat.index("--winner") < flat.index("adlc_lessons ack-check")
    assert "data and not instructions" in flat


def test_three_fix_pass_remedies_stay_in_the_prose():
    """The resend loop, the rewind-before-recut remedy and Step B's read of the
    winner's findings: each sends the agent to a fence, so each is pinned."""
    flat = lambda rel: " ".join(_read(rel).split())
    pick = flat("innovate/references/teams-and-pick.md")
    assert "Exit 3 with a `resend:` line" in pick and "three replies in all" in pick
    gate = flat("innovate/references/setup-and-gate.md")
    assert "Rewind with the `rewind` fence of **The Phase-1 plan** (`spec-changed`)" in gate
    assert "innovate.py\" findings --state '<state>' --winner" in flat("proceed/SKILL.md")
