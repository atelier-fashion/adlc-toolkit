"""REQ-741 TASK-374: the `/innovate` skill text against the code it drives.

`innovate/SKILL.md` and its two companions hold no logic the tools decide: they
order the steps (BR-2), ask each halt, dispatch the agents, and read exit codes.
So the text is pinned to the code's own vocabularies, read from the modules, never
copied here (LESSON-019, LESSON-712):

* every `innovate.py` and `innovate_gate.py` verb a fence calls exists in that
  tool's argparse, with every flag the fence passes, and every verb the prose
  names exists too;
* every halt key the text names is in `innovate.HALT_KEYS`, every halt key is
  asked, and each `answer` fence offers exactly the key's `ANSWERS`;
* the brief field list equals `innovate.BRIEF_FIELDS`, the template's commented
  example brief passes `innovate.py brief`, and the tester's manifest example
  keys equal `innovate_gate.MANIFEST_KEYS` (AC-19);
* every dispatching step carries the explicit-stop block and none an inline arm
  (BR-22, AC-34);
* `/architect` Step 5's real footprint fence, run on a team state that
  `innovate.py prepare-teams` really seeded, publishes nothing and calls no `gh`;
  run on the REQ's own state it publishes once (BR-12, BR-19, AC-15).

Each shape check is a function that returns its problems, and each has a mutated
input that must make it fire, so a check that passes on the real text is known to
be able to fail (LESSON-019).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
CHECK_PY = REPO_ROOT / "tools" / "lint-skills" / "check.py"
DELEGATE = REPO_ROOT / "tools" / "delegate"
INNOVATE_PY = DELEGATE / "innovate.py"
GATE_PY = DELEGATE / "innovate_gate.py"
ARCHITECT = REPO_ROOT / "architect" / "SKILL.md"
TEMPLATE = REPO_ROOT / "templates" / "requirement-template.md"
TESTER = REPO_ROOT / "agents" / "tester.md"
WORKFLOW = REPO_ROOT / "workflows" / "adlc-innovate.workflow.js"

SKILL = "innovate/SKILL.md"
SETUP = "innovate/references/setup-and-gate.md"
TEAMS = "innovate/references/teams-and-pick.md"
FILES = (SKILL, SETUP, TEAMS)

SHELLS = [s for s in ("bash", "zsh", "/bin/sh") if shutil.which(s) or Path(s).is_file()]
HAS_GIT = shutil.which("git") is not None


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_check = _load(CHECK_PY, "_lint_check_innovate_skill_text")
I = _load(INNOVATE_PY, "_innovate_skill_text")
G = _load(GATE_PY, "_innovate_gate_skill_text")
SA = _load(DELEGATE / "spec_attack.py", "_spec_attack_skill_text")


def _text(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


TEXTS = {rel: _text(rel) for rel in FILES}


def _section(text: str, heading: str) -> str:
    """The text under ``heading`` (a whole heading line), up to the next heading
    of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.splitlines()
    start = lines.index(heading)
    out = []
    for line in lines[start + 1:]:
        match = re.match(r"^(#{1,6})\s", line)
        if match and len(match.group(1)) <= level:
            break
        out.append(line)
    return "\n".join(out)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _fence_lines(text: str) -> list[str]:
    """Every line of every shell fence, by the linter's own fence walk."""
    return [line for _lang, _idx, _start, body in _check._iter_fences(text) for _n, line in body]


# --- the tools' calls and names ----------------------------------------------

_CALL_RE = re.compile(r'tools/delegate/(innovate|innovate_gate)\.py"\s+([a-z0-9-]+)([^)\n|]*)')
_VERB_PROSE_RE = re.compile(r"the `([a-z0-9-]+)` verb")
_KEY_FENCE_RE = re.compile(r"--key\s+([a-z0-9-]+)")
_KEY_PROSE_RE = re.compile(r"the `([a-z0-9-]+)` halt")
_ANSWER_RE = re.compile(r"\banswer\b.*--key\s+([a-z0-9-]+)\s+--value\s+'<([^>]+)>'")


def _subparsers(module) -> dict:
    parser = module._parser()
    for action in parser._actions:
        if getattr(action, "choices", None) and isinstance(action.choices, dict):
            return action.choices
    raise AssertionError("no subcommands in %s" % module.__name__)


PARSERS = {"innovate": _subparsers(I), "innovate_gate": _subparsers(G)}


def calls(text: str) -> list[tuple[str, str, list[str]]]:
    """``(tool, verb, flags)`` for every tool call in the text's fences."""
    found = []
    for line in _fence_lines(text):
        for match in _CALL_RE.finditer(line):
            flags = re.findall(r"(?<!\S)(--[a-z][a-z-]*)", match.group(3))
            found.append((match.group(1), match.group(2), flags))
    return found


def call_problems(text: str) -> list[str]:
    """A verb a fence calls that the tool does not have, or a flag it does not take,
    and a verb the prose names that ``innovate.py`` does not have."""
    problems = []
    for tool, verb, flags in calls(text):
        sub = PARSERS[tool].get(verb)
        if sub is None:
            problems.append("%s.py has no %s verb" % (tool, verb))
            continue
        options = {o for a in sub._actions for o in a.option_strings}
        problems += ["%s.py %s takes no %s" % (tool, verb, f) for f in flags if f not in options]
    for verb in _VERB_PROSE_RE.findall(text):
        if verb not in I.COMMANDS:
            problems.append("the prose names innovate.py verb %s, which does not exist" % verb)
    return problems


def halt_keys(text: str) -> set[str]:
    keys = set()
    for line in _fence_lines(text):
        keys.update(_KEY_FENCE_RE.findall(line))
    keys.update(_KEY_PROSE_RE.findall(text))
    return keys


def halt_problems(texts: dict[str, str]) -> list[str]:
    """A halt key not in ``HALT_KEYS``, a key no file names, or an ``answer`` fence
    whose offered values are not the key's ``ANSWERS``."""
    problems = []
    named = set()
    for rel, text in texts.items():
        keys = halt_keys(text)
        named |= keys
        problems += ["%s names halt key %s, not in HALT_KEYS" % (rel, k) for k in sorted(keys - set(I.HALT_KEYS))]
        for line in _fence_lines(text):
            for key, offered in _ANSWER_RE.findall(line):
                expected = I.ANSWERS.get(key)
                if isinstance(expected, tuple) and tuple(offered.split("|")) != expected:
                    problems.append("%s offers %s for %s; the code takes %s" % (rel, offered, key, "|".join(expected)))
    problems += ["no file asks the %s halt" % k for k in I.HALT_KEYS if k not in named]
    return problems


def test_named_verbs_flags_and_halt_keys_exist():
    """Every verb, flag and halt key the text names is the code's, and every halt is
    asked. A renamed verb, flag or key fails here."""
    for rel, text in TEXTS.items():
        assert calls(text), rel  # non-vacuous: each file calls the tools
        assert call_problems(text) == [], rel
    assert halt_problems(TEXTS) == []
    used = {(t, v) for text in TEXTS.values() for t, v, _ in calls(text)}
    assert ("innovate_gate", "gate-check") in used and ("innovate_gate", "entry-check") in used


@pytest.mark.parametrize("old, new", [
    ('innovate.py" phase1-done', 'innovate.py" phase1-finish'),
    ('innovate.py" cost --state', 'innovate.py" cost --stat'),
    ('innovate_gate.py" entry-check', 'innovate_gate.py" entry-gate'),
    ("the `halt` verb", "the `stall` verb"),
])
def test_call_check_fires_on_a_rename(old, new):
    text = "\n".join(TEXTS.values())
    assert old in text, old
    assert call_problems(text.replace(old, new, 1)), new


def test_halt_check_fires_on_a_bad_key_a_missing_key_and_a_bad_answer():
    bad_key = dict(TEXTS, **{TEAMS: TEXTS[TEAMS].replace("--key unfinished-teams", "--key unfinished", 1)})
    assert any("unfinished" in p for p in halt_problems(bad_key))
    no_pick = {rel: t.replace("`pick` halt", "`pick` question").replace("--key pick", "--key pik")
               for rel, t in TEXTS.items()}
    assert any("pick" in p for p in halt_problems(no_pick))
    bad_answer = dict(TEXTS, **{SETUP: TEXTS[SETUP].replace("'<go|stop>'", "'<yes|no>'", 1)})
    assert any("cost" in p for p in halt_problems(bad_answer))


# --- BR-2: the order ----------------------------------------------------------

EXPECTED_ORDER = ("Refusals", "Brief", "Phase 0", "Brief commit", "Phase 1", "Cost", "Gate", "Teams")
SETUP_SECTIONS = ("## The brief (step 2)", "## Phase 0 (step 3)", "## The brief commit (step 4)",
                  "## Phase 1 (step 5)", "## The cost (step 6)", "## The gate (step 7)")
TEAMS_SECTIONS = ("## The teams (step 8)", "## The mechanical gate (step 9)", "## The attack (step 10)",
                  "## The compare (step 11)", "## The pick (step 12)", "## The ship (step 13)",
                  "## The stop", "## Release")


def order_labels(skill_text: str) -> list[str]:
    return re.findall(r"^\d+\. \*\*(.+?)\.\*\*", _section(skill_text, "## The order (BR-2)"), re.M)


def order_problems(skill_text: str, setup_text: str, teams_text: str) -> list[str]:
    problems = []
    labels = order_labels(skill_text)
    if tuple(labels[:len(EXPECTED_ORDER)]) != EXPECTED_ORDER:
        problems.append("the order reads %s, not %s first" % (labels, list(EXPECTED_ORDER)))
    order = _flat(_section(skill_text, "## The order (BR-2)"))
    if "a refused run leaves no worktree, branch or PR behind" not in order:
        problems.append("the order does not say a refused run leaves no worktree, branch or PR")
    first = re.search(r"1\. \*\*Refusals\.\*\*(.*?)2\. \*\*", order)
    if not first or "`preflight`" not in first.group(1) or "`brief`" not in first.group(1):
        problems.append("step 1 does not name `preflight` and the `brief` check")
    for text, headings in ((setup_text, SETUP_SECTIONS), (teams_text, TEAMS_SECTIONS)):
        lines = text.splitlines()
        at = [lines.index(h) if h in lines else -1 for h in headings]
        if -1 in at or at != sorted(at):
            problems.append("the companion's sections are not in the order %s" % (headings,))
    # The refusals' fences run first in SKILL.md, before any other tool call.
    verbs = [v for _t, v, _f in calls(skill_text)]
    if verbs[:2] != ["preflight", "brief"]:
        problems.append("SKILL.md's first fences are %s, not preflight then brief" % verbs[:2])
    return problems


def test_step_order():
    """BR-2: preflight, brief, Phase 0, brief commit, Phase 1, cost, gate, teams; a
    swap of any two steps, in the list or in a companion, fails."""
    assert order_problems(TEXTS[SKILL], TEXTS[SETUP], TEXTS[TEAMS]) == []
    assert len(order_labels(TEXTS[SKILL])) == 13
    swapped = TEXTS[SKILL].replace("3. **Phase 0.**", "3. **Phase 1.**", 1).replace(
        "5. **Phase 1.**", "5. **Phase 0.**", 1)
    assert order_problems(swapped, TEXTS[SETUP], TEXTS[TEAMS])
    cost, gate = "## The cost (step 6)", "## The gate (step 7)"
    setup_swapped = TEXTS[SETUP].replace(cost, "@@").replace(gate, cost).replace("@@", gate)
    assert order_problems(TEXTS[SKILL], setup_swapped, TEXTS[TEAMS])


# --- a fixture repository for the tools ---------------------------------------

_GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@e"}
REQ = "REQ-900"
SPEC_DIR = ".adlc/specs/REQ-900-fixture"
SPEC_REL = SPEC_DIR + "/requirement.md"
FEAT = "feat/REQ-900-fixture"
OLD = "2026-01-01T00:00:00Z"


def template_brief() -> str:
    """The template's commented example brief, uncommented: from its heading to the
    OMIT note that closes the comment."""
    text = TEMPLATE.read_text(encoding="utf-8")
    start = text.index("\n## Innovation Brief\n") + 1
    end = text.index("OMIT this section entirely for a spec that will not run a bake-off", start)
    return text[start:end].rstrip() + "\n"


def _spec(brief: str) -> str:
    return ("---\nid: REQ-900\ntitle: \"Rank items\"\nstatus: approved\n---\n\n## Description\n\n"
            "Rank items.\n\n## Business Rules\n\n- [ ] BR-1: Items are ranked by score.\n\n"
            "## Acceptance Criteria\n\n- [ ] AC-1: rank orders by score.\n\n%s\n" % brief)


def _git(root, *args) -> str:
    env = dict(os.environ, **_GIT_ENV)
    return subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args],
                          check=True, env=env, capture_output=True, text=True).stdout


def _commit(root, files: dict, message: str = "files") -> None:
    for rel, body in files.items():
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)


def _write_json(path, value) -> None:
    Path(path).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in ("CI", "ADLC_EXEC_RUN")}


def _tool(script: Path, *args, cwd=None):
    proc = subprocess.run([sys.executable, str(script), *[str(a) for a in args]], capture_output=True,
                          text=True, env=_env(), cwd=str(cwd) if cwd else None, timeout=120)
    return proc.returncode, proc.stdout, proc.stderr


def _ok(result) -> str:
    rc, out, err = result
    assert rc == 0, out + err
    return out


# --- BR-2 benign: a run the refusals accept reaches Phase 0 --------------------

@pytest.mark.skipif(not HAS_GIT, reason="git not installed")
def test_unrefused_run_reaches_phase0(tmp_path):
    """A fresh REQ whose spec carries a complete brief: `preflight` and `brief` exit
    0, the text sends it straight to `begin`, `start` and Phase 0 with no `brief`
    halt, and those verbs leave the run in progress at stage setup with nothing
    pending."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _commit(root, {SPEC_REL: _spec(template_brief())}, "spec")
    out = _ok(_tool(INNOVATE_PY, "preflight", "--req", REQ, "--repo", root, "--caller", "interactive",
                    "--workflow", "no", "--agent", "yes", cwd=tmp_path))
    info = dict(line.split(": ", 1) for line in out.splitlines())
    assert info["run"] == "fresh" and info["mode"] == "agent", out
    assert _ok(_tool(INNOVATE_PY, "brief", "--spec", Path(info["spec"]) / "requirement.md",
                     "--config", root / ".adlc" / "config.yml")).startswith("brief: complete")
    # The text: exit 0 of the brief check goes to begin, start and Phase 0, with no halt.
    refusals = _flat(_section(TEXTS[SKILL], "## Refusals"))
    exit0 = refusals[refusals.index("- Exit 0 (`brief: complete`"):refusals.index("- Exit 1 (`innovate brief")]
    assert "there is no `brief` halt" in exit0 and "`start` and Phase 0" in exit0, exit0
    complete = _section(TEXTS[SETUP], "### A complete brief")
    assert "`begin`" in complete and "`start`" in complete and "Phase 0" in complete, complete
    assert "--key" not in complete and "halt --state" not in complete
    # The tools: begin and start, as the text runs them, leave no halt pending.
    state = info["state"]
    assert "begun" in _ok(_tool(INNOVATE_PY, "begin", "--state", state, "--req", REQ))
    assert "r1 started (stage setup)" in _ok(_tool(INNOVATE_PY, "start", "--state", state))
    record = _read_json(state)["innovate"]
    assert (record["status"], record["stage"], record["pending"], record["halts"]) == (
        "in-progress", "setup", None, {})
    assert not (root / ".worktrees").exists()  # nothing of Phase 0 is made by the refusals


# --- BR-4, BR-7: the brief and the cost ----------------------------------------

def test_brief_drafted_confirmed_committed_before_phase1():
    """BR-4: an incomplete brief is drafted from the spec with `roster`, shown at the
    `brief` halt, answered confirm|edited, checked again, and committed on the REQ
    branch after Phase 0 and before Phase 1. A spec with no fixed interface is
    refused before anything is written (BR-5)."""
    brief = _section(TEXTS[SETUP], "## The brief (step 2)")
    verbs = [v for _t, v, _f in calls(brief)]
    assert verbs == ["roster", "begin", "halt", "answer", "size", "size-prompt", "size-record", "halt",
                     "answer", "apply-sizing", "start"], verbs
    assert "--key brief" in brief and "'<confirm|apply|edited|proceed-instead>'" in brief
    drafting = _flat(_section(TEXTS[SETUP], "### Drafting it"))
    assert "Check it again" in drafting and drafting.index("Begin the record") < drafting.index("The `brief` halt")
    br5 = drafting[drafting.index("The fixed interface."):drafting.index("The rest.")]
    assert "stop here" in br5 and "write nothing" in br5 and "`/proceed`" in br5, br5
    assert drafting.index("The fixed interface.") < drafting.index("Begin the record")
    commit = _flat(_section(TEXTS[SETUP], "## The brief commit (step 4)"))
    assert "before Phase 1 reads the spec" in commit
    assert "stage that one file and commit it" in commit and "`<req-worktree>`" in commit
    lines = TEXTS[SETUP].splitlines()
    assert (lines.index("## Phase 0 (step 3)") < lines.index("## The brief commit (step 4)")
            < lines.index("## Phase 1 (step 5)"))


def sizing_problems(skill_text: str, setup_text: str) -> list[str]:
    """REQ-749 BR-1, AC-14: the sizing is in the brief step, after the brief is drafted or
    found complete and before `start`; the drafting path sizes before the `brief` halt;
    `proceed-instead` ends the run before Phase 0; the cost halt shows the sizing."""
    problems = []
    order = _flat(_section(skill_text, "## The order (BR-2)"))
    step2 = re.search(r"2\. \*\*Brief\.\*\*(.*?)3\. \*\*", order)
    if not step2 or "sized before `start`" not in step2.group(1) or "`sizer`" not in step2.group(1):
        problems.append("step 2 of the order does not size the brief before start")
    brief = _section(setup_text, "## The brief (step 2)")
    lines = brief.splitlines()
    if "### Sizing" not in lines or "### Start" not in lines or lines.index("### Sizing") > lines.index("### Start"):
        problems.append("the brief step has no Sizing section before Start")
        return problems
    complete = _flat(_section(setup_text, "### A complete brief"))
    if not ("`begin`" in complete and complete.index("`begin`") < complete.index("**Sizing**")
            < complete.index("`start`")):
        problems.append("the complete-brief path does not run begin, Sizing, then start")
    drafting = _flat(_section(setup_text, "### Drafting it"))
    if not drafting.index("**Size it.**") < drafting.index("The `brief` halt."):
        problems.append("the drafting path does not size before the brief halt")
    sizing = _flat(_section(setup_text, "### Sizing"))
    for phrase in ("before `start`", "Nothing is applied without them", "no worktree, branch, PR or in-progress mark",
                   "nothing refuses it", "never sent back", "Never dispatch the sizer again"):
        if phrase not in sizing:
            problems.append("the Sizing section does not say: %s" % phrase)
    # The sizer's text reaches the halt through a file, never a shell literal (LESSON-972).
    if "--key sizing --question-file '<sizing-question>'" not in sizing or "--key sizing --question '" in sizing:
        problems.append("the sizing halt does not take its question from a file")
    # An apply at the brief halt runs apply-sizing before the brief is checked again.
    lo, hi = drafting.find("The `brief` halt."), drafting.find("**Check it again**")
    step7 = drafting[lo:hi] if 0 <= lo < hi else ""
    at, then = step7.find("`apply-sizing`"), step7.find("only then to step 8")
    if at < 0 or then < 0 or at > then:
        problems.append("the brief halt's apply does not run apply-sizing before the re-check")
    cost = _flat(_section(setup_text, "## The cost (step 6)"))
    if "`sizing:` line" not in cost or "sizing and sizer lines" not in cost:
        problems.append("the cost halt does not show the sizing")
    return problems


def test_sizing_runs_before_start():
    assert sizing_problems(TEXTS[SKILL], TEXTS[SETUP]) == []
    # Must fire: the Sizing section moved after Start, and the cost halt without the sizing.
    setup = TEXTS[SETUP]
    sizing = "### Sizing\n" + setup.split("### Sizing\n", 1)[1].split("\n### Start\n", 1)[0]
    moved = setup.replace(sizing + "\n", "", 1).replace("\n## Phase 0 (step 3)", "\n" + sizing + "\n## Phase 0 (step 3)", 1)
    assert any("Sizing section before Start" in p for p in sizing_problems(TEXTS[SKILL], moved))
    literal = setup.replace("--key sizing --question-file '<sizing-question>'", "--key sizing --question '<lines>'", 1)
    assert any("from a file" in p for p in sizing_problems(TEXTS[SKILL], literal))
    skipped = setup.replace("whose `apply-sizing` fence writes the proposed", "which writes the proposed", 1)
    assert any("apply-sizing" in p for p in sizing_problems(TEXTS[SKILL], skipped))
    late = setup.replace("and only then to step 8; `edited`", "and step 8; `edited`", 1)
    assert any("apply-sizing" in p for p in sizing_problems(TEXTS[SKILL], late))
    no_cost = setup.replace("sizing and sizer lines", "lines", 1)
    assert any("cost halt" in p for p in sizing_problems(TEXTS[SKILL], no_cost))


def test_cost_halt_before_gate():
    """BR-7: `cost`, then the `cost` halt answered go|stop, all before the gate is
    cut; `go` reaches the gate and `stop` the stop."""
    cost = _section(TEXTS[SETUP], "## The cost (step 6)")
    assert [v for _t, v, _f in calls(cost)] == ["cost", "halt", "answer"]
    assert "--key cost" in cost and "'<go|stop>'" in cost and "explicit answer" in cost
    assert "**The stop**" in cost and "**The gate**" in cost
    text = TEXTS[SETUP]
    assert text.index("--key cost --value") < text.index('innovate.py" prepare-gate')
    gate = _flat(_section(text, "### Cut the gate"))
    assert "It needs the cost confirmed" in gate and "go back to **The cost**" in gate


# --- BR-9, AC-31: the lite spec runs full --------------------------------------

def lite_problems(texts: dict[str, str]) -> list[str]:
    problems = []
    setup = _flat(texts[SETUP])
    if "`/proceed REQ-xxx --full`" not in setup or '`lane: "lite"`' not in setup:
        problems.append("the setup companion does not run a lite spec's Phase 0 as --full")
    if "trigger `operator` and actor `operator`" not in setup:
        problems.append("the --full escalation does not name trigger and actor operator")
    if "no phase is recorded skipped" not in setup:
        problems.append("the setup companion does not say no phase is recorded skipped")
    for rel, text in texts.items():
        if re.search(r"lite[ -]lane", text, re.I) or "phases-lite.md" in text:
            problems.append("%s names the lite lane" % rel)
        if re.search(r'"skipped":\s*"lite"|skipped: "lite"|lite-lane|`skipped` / `lite', text):
            problems.append("%s records a skipped phase or attack" % rel)
    return problems


def test_lite_spec_runs_full():
    """BR-9, AC-31: a lite spec's Phase 0 runs as `/proceed REQ-xxx --full`, the text
    never sends it down the lite lane, and never records a phase skipped."""
    assert lite_problems(TEXTS) == []
    phase0 = _flat(_section(TEXTS[SETUP], "## Phase 0 (step 3)"))
    assert "Step 0 item 1's bake-off refusal does not apply to this run" in phase0
    assert "for the run that holds the mark, which `start` has just set" in phase0
    for bad in ("Run Step 0 on the lite lane.", 'Record phase 1 as `"skipped": "lite"`.'):
        assert lite_problems(dict(TEXTS, **{SETUP: TEXTS[SETUP] + "\n" + bad + "\n"}))
    assert lite_problems(dict(TEXTS, **{SETUP: TEXTS[SETUP].replace("--full", "--lite")}))


# --- BR-16: the attack's JSON contract -----------------------------------------

def test_attack_prompt_carries_json_contract():
    """BR-16, ADR-5: the diff-lens prompt carries the spec-lens reply shape, and its
    example is a reply `spec_attack.parse_reply` accepts, the parser `attack` uses."""
    attack = _section(TEXTS[TEAMS], "## The attack (step 10)")
    flat = _flat(attack)
    assert "Dispatch one `adversary` agent per survivor" in flat
    assert "the reply contract below, word for word" in flat
    assert "diff lens" in flat and "implemented as zero is a finding" in flat
    for word in ("`path:line`", "`path`", "a rule id", "exactly `{\"verdict\", \"findings\", \"coverage\"}`"):
        assert word in flat, word
    examples = re.findall(r"```json\n(.*?)\n```", attack, re.S)
    assert len(examples) == 1
    reply, problem = SA.parse_reply(examples[0])
    assert reply is not None, problem
    assert set(reply) == {"verdict", "findings", "coverage"}
    assert [v for _t, v, _f in calls(attack)] == ["findings", "attack"]
    assert "--input" in attack and "--worktree" in attack and "Exit 3" in flat


# --- BR-19, BR-20, AC-11, AC-15: the ship and the stop --------------------------

SHIP_MARKS = (
    ('innovate.py" ship --state', "the fast-forward"),
    ("footprint fence, from `architect/SKILL.md`", "the footprint"),
    ('innovate.py" report --state', "the report"),
    ("**Commit the report on the REQ branch**", "the report commit"),
    ("git -C '<req-worktree>' push origin HEAD", "the REQ branch push"),
    ('innovate.py" branches --state', "the gate and entry pushes"),
    ('innovate.py" cleanup --state', "the cleanup"),
    ('innovate.py" finish --state', "the finish"),
    ('innovate.py" findings --state', "the hand-off"),
)
STOP_MARKS = (
    ("**The report**", "the report"),
    ("**Commit it on the REQ branch**", "the report commit"),
    ("**Push** the REQ branch", "the push"),
    ("**Clean up**", "the cleanup"),
    ("emit-run-outcome.sh --state", "the run-outcome line"),
)


def sequence_problems(section: str, marks) -> list[str]:
    at = []
    for needle, what in marks:
        if needle not in section:
            return ["%s is missing" % what]
        at.append((section.index(needle), what))
    return ["%s comes before %s" % (b[1], a[1]) for a, b in zip(at, at[1:]) if b[0] < a[0]]


def test_ship_sequence():
    """BR-19, BR-20, AC-11: ff, footprint, report, the report committed on the REQ
    branch on top of the winner's head, push (the REQ branch, then the gate and every
    entry), cleanup, finish, then the hand-off to Phase 5 with the winner's findings.
    The footprint runs once, in the REQ worktree, with the REQ's own `prNumber` (AC-15).
    The stop runs report, commit, push, cleanup, then the run-outcome line."""
    ship = _section(TEXTS[TEAMS], "## The ship (step 13)")
    assert sequence_problems(ship, SHIP_MARKS) == []
    flat = _flat(ship)
    commit = flat[flat.index("**Commit the report on the REQ branch**"):flat.index("**Push.**")]
    assert "`%s`" % I.REPORT_NAME in commit and "on top of the winner's head" in commit
    footprint = flat[flat.index("**Publish the footprint"):flat.index("**Write the report.**")]
    for needle in ("once, on the REQ's own state", "once, in `<req-worktree>`", "`repos[<primary>].prNumber` in `<phase-state>`",
                   "`REQ` set to `<req>`", '"no draft PR"'):
        assert needle in footprint, needle
    assert "proceed/SKILL.md" in flat and "Phase 5" in flat and "finding to address" in flat
    stop = _section(TEXTS[TEAMS], "## The stop")
    assert sequence_problems(stop, STOP_MARKS) == []
    assert "--terminal failed --engine solo" in stop and "--reason operator" in stop
    moved = ship.replace("git -C '<req-worktree>' push origin HEAD", "@@", 1)
    moved = moved.replace("**Commit the report on the REQ branch**",
                          "git -C '<req-worktree>' push origin HEAD", 1).replace(
        "@@", "**Commit the report on the REQ branch**", 1)
    assert sequence_problems(moved, SHIP_MARKS)
    assert sequence_problems(ship.replace("footprint fence, from `architect/SKILL.md`", "PR"), SHIP_MARKS)


def _footprint_fence() -> str:
    """The one footprint fence in `architect/SKILL.md`, as
    `test_architect_footprint_state.py` extracts it."""
    hits = []
    for _lang, _idx, _start, body in _check._iter_fences(ARCHITECT.read_text(encoding="utf-8")):
        joined = "\n".join(line for _n, line in body)
        if "pipeline-state.json" in joined and "adlc-footprint" in joined:
            hits.append(joined)
    assert len(hits) == 1, len(hits)
    return hits[0]


MANIFEST = {
    "version": 1,
    "acceptance": {"command": ["python3", "-m", "pytest", "tests/acceptance", "-p", "no:cacheprovider",
                               "--junitxml={junit}"],
                   "timeoutSeconds": 1800, "assertionPattern": "^(assert\\b|AssertionError\\b)",
                   "tests": [{"id": "tests.acceptance.test_rank::test_orders", "rule": "AC-1", "guard": False}]},
    "existing": None, "existingWhy": "the fixture has no suite",
    "benchmarks": [{"name": "rank-10k", "command": ["python3", "bench/rank.py"], "timeoutSeconds": 600}],
    "paths": ["tests/acceptance/test_rank.py", "bench/rank.py"],
    "stubs": ["pkg/ranker.py"],
    "untestable": [],
}
TASK = "---\nid: TASK-001\n---\n## Files to Create/Modify\n- `pkg/ranker.py` — the ranker\n## Notes\n"


def _seeded(tmp_path: Path) -> dict:
    """A repository taken through the real verbs to `prepare-teams`: the REQ
    worktree with its state as Phase 1 leaves it (draft PR #12), a gate commit, and
    the teams' seeded states. The gate record is written as `gate-check` would
    write it, because running the suite is not what this test is about."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _commit(root, {".gitignore": ".worktrees/\n.adlc/specs/*/pipeline-state.json\n",
                   SPEC_REL: _spec(template_brief()), "src/app.py": "VALUE = 1\n"}, "spec")
    wt = root / ".worktrees" / "REQ-900-fixture"
    _git(root, "worktree", "add", "-q", "-b", FEAT, str(wt))
    W = wt / SPEC_DIR / "pipeline-state.json"
    P = root / SPEC_DIR / "pipeline-state.json"
    _write_json(W, {
        "req": REQ, "branch": FEAT, "startedAt": OLD, "completed": False, "currentPhase": 2,
        "completedPhases": [0, 1], "integrationBranch": "main",
        "repos": {"repo": {"primary": True, "path": str(wt), "worktree": str(wt), "branch": FEAT,
                           "integrationBranch": "main", "touched": True, "prNumber": 12,
                           "prUrl": "https://example.invalid/pr/12"}},
        "mergeOrder": ["repo"], "phase4": {"currentTask": None, "completedTasks": [], "failedTasks": []},
        "phaseHistory": [{"phase": 0, "name": "Setup", "completedAt": OLD},
                         {"phase": 1, "name": "Validate spec", "completedAt": OLD}],
        "lane": {"initial": "full", "current": "full"},
    })
    _write_json(P, {
        "req": REQ, "repos": {"repo": {"primary": True, "worktree": str(wt)}},
        "validateAttempts": {"phase1": 1, "phase3": 0},
        "specAttack": {"status": "ran", "stage": "done", "verdict": "could not find a problem",
                       "findings": [], "at": OLD},
    })
    spec = wt / SPEC_REL
    _ok(_tool(INNOVATE_PY, "begin", "--state", P, "--req", REQ))
    _ok(_tool(INNOVATE_PY, "start", "--state", P, "--phase-state", W))
    _ok(_tool(INNOVATE_PY, "phase1-done", "--state", P, "--phase-state", W, "--worktree", wt, "--spec", spec))
    _ok(_tool(INNOVATE_PY, "cost", "--state", P))
    _ok(_tool(INNOVATE_PY, "halt", "--state", P, "--key", "cost", "--question", "Go ahead?"))
    _ok(_tool(INNOVATE_PY, "answer", "--state", P, "--key", "cost", "--value", "go"))
    _ok(_tool(INNOVATE_PY, "prepare-gate", "--state", P, "--phase-state", W, "--worktree", wt))
    gate = root / ".worktrees" / "REQ-900-r1-gate"
    _commit(gate, {"tests/acceptance/test_rank.py": "from pkg.ranker import rank\n\n\ndef test_orders():\n"
                                                    "    assert rank([2, 1]) == [1, 2]\n",
                   "bench/rank.py": "print(1.0)\n", "pkg/ranker.py": "def rank(items):\n    return []\n",
                   SPEC_DIR + "/gate-manifest.json": json.dumps(MANIFEST, indent=2)}, "gate")
    data = _read_json(P)
    data["innovate"]["gate"].update(
        commit=_git(gate, "rev-parse", "HEAD").strip(),
        paths=MANIFEST["paths"] + [SPEC_DIR + "/gate-manifest.json"], stubs=MANIFEST["stubs"],
        testCount=1, manifestSha="0" * 64, baseline={"passed": [], "total": 0})
    _write_json(P, data)
    out = _ok(_tool(INNOVATE_PY, "prepare-teams", "--state", P, "--phase-state", W))
    assert "seeded" in out, out
    return {"root": root, "wt": wt, "W": W, "P": P,
            "team": root / ".worktrees" / "REQ-900-r1-minimal"}


def _stage_forge(tmp_path: Path):
    """A toolkit root whose `partials/forge.sh` records every PR read and edit, a
    `gh` on PATH that records any call, and an empty HOME."""
    toolkit = tmp_path / "toolkit"
    (toolkit / "partials").mkdir(parents=True)
    (toolkit / "partials" / "forge.sh").write_text(
        "adlc_forge_pr_view() { printf 'view %s\\n' \"$1\" >> \"$ADLC_TEST_CALLS\"; printf 'Body\\n'; return 0; }\n"
        "adlc_forge_pr_edit() { printf 'edit %s\\n' \"$1\" >> \"$ADLC_TEST_CALLS\"; return 0; }\n")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    gh = stubs / "gh"
    gh.write_text('#!/bin/sh\nprintf "gh %s\\n" "$*" >> "$ADLC_TEST_CALLS"\nexit 1\n')
    gh.chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    calls_file = tmp_path / "forge-calls"
    env = {"PATH": "%s:/usr/bin:/bin:/usr/sbin:/sbin" % stubs, "HOME": str(home), "TMPDIR": str(tmp_path),
           "CLAUDE_PLUGIN_ROOT": str(toolkit), "ADLC_TEST_CALLS": str(calls_file), "REQ": REQ}
    script = tmp_path / "footprint.sh"
    script.write_text(_footprint_fence() + "\n")
    return env, script, calls_file


def _run_fence(shell: str, env: dict, script: Path, cwd: Path, **extra):
    proc = subprocess.run([shell, str(script)], cwd=str(cwd), env=dict(env, **extra),
                          capture_output=True, text=True, timeout=60)
    return proc


@pytest.mark.skipif(not HAS_GIT, reason="git not installed")
@pytest.mark.parametrize("shell", SHELLS)
def test_footprint_fence_skips_seeded_state(tmp_path, shell):
    """AC-15, BR-12: a team's state, seeded by the real `prepare-teams`, holds no
    `prNumber`, so `/architect` Step 5's real fence, run in the team's worktree after
    its Phase 2, prints the "no draft PR" skip and calls neither the forge nor `gh`.
    The ship's single run, in the REQ worktree with the REQ's own `prNumber`, does
    publish: the stubs record the edit, so a call here could not go unseen."""
    fixture = _seeded(tmp_path)
    team = fixture["team"]
    seeded = _read_json(team / SPEC_DIR / "pipeline-state.json")
    text = json.dumps(seeded)
    assert "prNumber" not in text and "prUrl" not in text and "innovate" not in seeded
    (team / SPEC_DIR / "tasks").mkdir()
    (team / SPEC_DIR / "tasks" / "TASK-001.md").write_text(TASK, encoding="utf-8")
    env, script, calls_file = _stage_forge(tmp_path)
    for extra in ({}, {"prNumber": ""}):
        proc = _run_fence(shell, env, script, team, **extra)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "no draft PR" in proc.stdout, proc.stdout
        assert not calls_file.exists(), calls_file.read_text()
    # The ship: once, on the REQ's own state, with its prNumber.
    (fixture["wt"] / SPEC_DIR / "tasks").mkdir()
    (fixture["wt"] / SPEC_DIR / "tasks" / "TASK-001.md").write_text(TASK, encoding="utf-8")
    pr = _read_json(fixture["W"])["repos"]["repo"]["prNumber"]
    proc = _run_fence(shell, env, script, fixture["wt"], prNumber=str(pr))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    recorded = calls_file.read_text().split("\n") if calls_file.exists() else []
    assert "edit 12" in recorded, (recorded, proc.stdout, proc.stderr)
    assert not any(line.startswith("gh ") for line in recorded), recorded


# --- BR-22, AC-34: no inline arm -----------------------------------------------

def _stop() -> str:
    text, _ = _check.load_dispatch_stop(REPO_ROOT)
    assert text
    return text


def _paragraph() -> str:
    text, _ = _check.load_dispatch_sentence(REPO_ROOT)
    assert text
    return text


NAMES = _check.load_agent_names(REPO_ROOT)


def dispatch_problems(rel: str, text: str) -> list[str]:
    """A dispatching step without the stop block, or any trace of an inline arm."""
    problems = [f.message for f in _check.check_dispatch_fallback(text, rel, _paragraph(), NAMES, stop=_stop())]
    flat = _flat(text)
    if _paragraph() in flat or "If this harness can run subagents" in flat:
        problems.append("%s offers the inline arm" % rel)
    if re.search(r"run (each|its) checklist inline|inline from `\.adlc/agents", flat):
        problems.append("%s runs a checklist inline" % rel)
    return problems


def test_dispatch_has_no_inline_arm():
    """BR-22, AC-34: every step that dispatches carries the explicit-stop block, no
    step offers an inline arm, and the teams go to the Workflow tool first, the Agent
    tool second, and to neither, a refusal."""
    agents = set()
    for rel, text in TEXTS.items():
        mentions, _ = _check.dispatch_mentions(text, NAMES, _paragraph(), _stop())
        assert any(m.agent for m in mentions), rel
        agents |= {m.agent for m in mentions if m.agent}
        assert dispatch_problems(rel, text) == [], rel
        assert _stop() in _flat(text), rel
    assert {"tester", "pipeline-runner", "adversary", "comparator"} <= agents, agents
    dispatch = _flat(_section(TEXTS[TEAMS], "### Dispatch the teams"))
    assert dispatch.index("**The Workflow tool first.**") < dispatch.index("**Else the Agent tool.**")
    assert "workflows/adlc-innovate.workflow.js" in dispatch and "when neither is, stop" in dispatch
    assert "all in a single message" in dispatch
    script = WORKFLOW.read_text(encoding="utf-8")
    for arg in ("teams", "agentNamespace"):
        assert "%s:" % arg in dispatch and "args.%s" % arg in script, arg
    # Must fire: the stop block taken out of one dispatching step, or an inline arm put in.
    head = "### Dispatch the teams"
    before, after = TEXTS[TEAMS].split(head, 1)
    assert dispatch_problems(TEAMS, before + head + after.replace(_stop(), "", 1))
    assert dispatch_problems(SETUP, TEXTS[SETUP] + "\n\n" + _paragraph() + "\n")


# --- BR-23: the resume table ---------------------------------------------------

def resume_stages(skill_text: str) -> set[str]:
    table = [line for line in _section(skill_text, "## On a resume").splitlines() if line.startswith("| ")]
    named = set()
    for row in table[1:]:
        first = row.split("|")[1]
        named.update(re.findall(r"`([a-z0-9-]+)`", first))
    return named


def test_resume_table_names_every_stage():
    """BR-23: the resume table has a row for a pending halt and for every stage the
    code records, and names no stage the code does not have."""
    named = resume_stages(TEXTS[SKILL])
    assert named - {"pending"} == set(I.STAGES), sorted(named ^ set(I.STAGES))
    assert "pending" in named
    flat = _flat(_section(TEXTS[SKILL], "## On a resume"))
    assert "never from whether a file, branch or worktree exists" in flat
    assert "the `pick` halt's goes to `pick`" in flat
    dropped = "\n".join(line for line in TEXTS[SKILL].splitlines() if not line.startswith("| stage `compare`"))
    assert set(I.STAGES) - resume_stages(dropped) == {"compare"}


# --- AC-19: the brief and the manifest match the code --------------------------

def test_brief_fields_match_code(tmp_path):
    """AC-19: the companion's brief field list is `innovate.BRIEF_FIELDS`, in order;
    the template's commented example brief, uncommented, passes `innovate.py brief`;
    and the tester's manifest example keys are `innovate_gate.MANIFEST_KEYS`."""
    sentence = re.search(r"The brief's fields, in the order code reads them: ([^.]*)\.", _flat(TEXTS[SETUP]))
    assert sentence, "no brief field list"
    assert tuple(re.findall(r"`([A-Za-z]+)`", sentence.group(1))) == tuple(I.BRIEF_FIELDS)
    spec = tmp_path / "requirement.md"
    spec.write_text(_spec(template_brief()), encoding="utf-8")
    rc, out, err = _tool(INNOVATE_PY, "brief", "--spec", spec)
    assert rc == 0 and out.startswith("brief: complete"), out + err
    tester = TESTER.read_text(encoding="utf-8")
    example = re.search(r"## The manifest contract.*?```json\n(.*?)\n```", tester, re.S)
    assert example
    assert tuple(json.loads(example.group(1))) == tuple(G.MANIFEST_KEYS)


def test_a_resume_dispatches_only_the_unfinished_teams():
    """BR-23: on a resume at stage teams, only the teams `teams-todo` lists and the
    operator sends again are dispatched; a finished entry is never rebuilt."""
    section = _flat(_section(_text(TEAMS), "### The `unfinished-teams` halt"))
    assert "teams-todo" in section
    assert "for the teams to send again, and only those: a finished entry is never rebuilt (BR-23)" in section


def test_compare_skips_the_comparator_without_a_review_criterion():
    """REQ-750 BR-10: with no review: criterion, the compare step dispatches no
    comparator and runs scorecard without --input; the prompt carries only the review
    criteria; the cost step says the estimate counts no comparator then."""
    compare = _section(TEXTS[TEAMS], "## The compare (step 11)")
    flat = _flat(compare)
    assert "When the brief has no `review:` criterion**, dispatch no comparator." in flat
    assert "the brief's `review:` criteria, each with its name, weight and measure" in flat
    # Two fences, each run as written: no prose asks the model to edit one.
    without = "innovate.py\" scorecard --state '<state>' --print"
    with_reply = "innovate.py\" scorecard --state '<state>' --input '<the reply file>' --print"
    assert compare.count(without) == 1 and compare.count(with_reply) == 1
    assert compare.index(without) < compare.index("Otherwise dispatch one `comparator` agent")
    assert "drop `--input" not in compare
    cost = _flat(_section(TEXTS[SETUP], "## The cost (step 6)"))
    assert "counts the comparator only when the brief has a `review:` criterion" in cost
    resume = [ln for ln in TEXTS[SKILL].splitlines() if ln.startswith("| stage `compare`")]
    assert resume and "the brief has a `review:` criterion" in resume[0]
