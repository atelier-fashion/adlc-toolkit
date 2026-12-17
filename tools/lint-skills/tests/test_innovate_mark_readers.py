"""REQ-741 TASK-373 — the bake-off's mark in skill text, and Gate Protocol rules 3b and 3c.

`/proceed`'s Preflight, the legacy `/sprint` Step 1, the workflow and exec engine sentences
and `/status` read BR-3's mark (`innovate.status` at `in-progress` or `stopped`) by prose or
by one `/status` fence (ADR-7). `proceed/phases-state.md` documents the `innovate` key and
the two Gate Protocol rules the bake-off writes against (ADR-3, ADR-4).

What only the text can get wrong is pinned here: that each site names both mark statuses
and no other, that the stopped case names `--release`, that rules 3b and 3c sit between 3a
and 4 and name exactly what `innovate.py` writes (driven, not read), that the `/status`
fence prints `innovate.py status`'s own lines and nothing without a bake-off, and that no
edit pulls the innovate skill or its agents into the exec file set. `innovate.py` is loaded
by path, as its siblings load one another, so its vocabularies are the reference (LESSON-712).
"""

import importlib.util
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
INNOVATE_PY = os.path.join(ROOT, "tools", "delegate", "innovate.py")

_spec = importlib.util.spec_from_file_location("innovate_mark_readers_innovate", INNOVATE_PY)
IV = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(IV)

sys.path.insert(0, os.path.join(ROOT, "tools", "adlc"))
import exec_prompt as ep  # noqa: E402
import fence_census as fc  # noqa: E402

#: Files ADR-7 keeps out of the exec set: the skill and the three agents only it dispatches.
INNOVATE_ONLY = ("innovate/SKILL.md", "agents/tester.md", "agents/comparator.md", "agents/sizer.md")
#: Two backticked words joined by "or": how every site names the mark's two statuses.
_PAIR_RE = re.compile(r"`([a-z][a-z-]*)` or `([a-z][a-z-]*)`")
_EVENT_RE = re.compile(r'"event": "(innovate-[a-z-]+)"')


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as handle:
        return handle.read()


def _section(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def _lines_naming(text, word):
    return [line for line in text.splitlines() if word in line]


def _mark_names(snippet):
    """Every status a mark sentence names as the mark: each word of each "`a` or `b`" pair."""
    return {name for pair in _PAIR_RE.findall(snippet) for name in pair}


def _sentences(text):
    return [s for s in re.split(r"(?<=\.)\s+", " ".join(text.split())) if s]


def _preflight_bullet():
    item1 = _section(_read("proceed/phase-0-setup.md"), "1. **Preflight**", "\n2. **Resolve repo registry**")
    found = _lines_naming(item1, "`innovate`")
    assert len(found) == 1, found
    return found[0]


def _legacy_item():
    step1 = _section(_read("sprint/SKILL.md"), "### Step 1: Identify Sprint REQs", "### Step 2:")
    found = [line for line in _lines_naming(step1, "`innovate`") if re.match(r"^\d+\. ", line)]
    assert len(found) == 1, found
    return found[0]


def _gate_protocol():
    text = _read("proceed/phases-state.md")
    return text[text.index("**Gate Protocol — follow exactly**"):]


def _rule(number):
    found = [line for line in _gate_protocol().splitlines() if line.startswith("%s. **" % number)]
    assert len(found) == 1, (number, found)
    return found[0]


def _named_keys(entry_text):
    return set(re.findall(r'"([A-Za-z]+)":', entry_text))


# --------------------------------------------------------------------------- the detectors fire

def test_mark_pair_detector_fires_on_a_planted_status():
    """LESSON-906: the pair detector the site tests lean on sees a status that is not a mark."""
    assert _mark_names("whose `status` is `in-progress` or `running`") == {"in-progress", "running"}
    assert not _mark_names("whose `status` is `in-progress`") >= set(IV.MARK_STATUSES)


def test_invoke_detector_fires_on_planted_text():
    """The census's own detector, on the phrasings ADR-7's prose avoids."""
    agents = sorted(set(fc.agent_names(ROOT)) | {"tester", "comparator"})
    assert "innovate/SKILL.md" in fc.invoked_files("then run `/innovate REQ-xxx` again", agents)
    assert "agents/tester.md" in fc.invoked_files("dispatch the `tester`", agents)
    assert "agents/comparator.md" in fc.invoked_files("read agents/comparator.md", agents)
    assert "innovate/references/setup-and-gate.md" in fc.invoked_files(
        "follow innovate/references/setup-and-gate.md", agents)


# --------------------------------------------------------------------------- /proceed Preflight

def test_proceed_preflight_refuses_both_marks():
    """BR-3, BR-15, AC-14: item 1 refuses a REQ held by either mark, with the status and the
    ways forward, whatever its status and phase age."""
    bullet = _preflight_bullet()
    assert bullet.lstrip().startswith("- ")
    assert _mark_names(bullet) == set(IV.MARK_STATUSES)
    assert "refuse the REQ" in bullet
    assert "Name the status in the refusal, with the ways forward" in bullet
    assert "primary-path `pipeline-state.json`" in bullet
    assert "whatever the REQ's status" in bullet and "`currentPhase`" in bullet
    assert "however long its phase has not moved" in bullet
    assert "An in-progress run is resumed with `/innovate REQ-xxx`" in bullet
    text = _read("proceed/phase-0-setup.md")
    assert not re.search(r"\b[Rr]un\s+(?:the\s+)?`/innovate", text)
    assert not any(rel.startswith("innovate/") for rel in fc.invoked_files(text, ()))


def test_stopped_refusal_names_release():
    """AC-26: the stopped case names `--release`, and what `/proceed` does after it."""
    bullet = _preflight_bullet()
    released = [s for s in _sentences(bullet) if "--release" in s]
    assert len(released) == 1, released
    sentence = released[0]
    assert sentence.startswith("After a stopped run"), sentence
    assert "`/innovate REQ-xxx --release` clears the mark" in sentence
    assert "`/proceed REQ-xxx` continues from Phase 2" in sentence


# --------------------------------------------------------------------------- /sprint

def test_legacy_sprint_excludes_held_req():
    """BR-3, AC-14: legacy Step 1 excludes a held REQ whatever its phase age, and Step 2's
    pre-flight table shows why."""
    item = _legacy_item()
    assert item.startswith("6. Exclude any REQ held by a bake-off")
    assert _mark_names(item) == set(IV.MARK_STATUSES)
    assert "whatever its status, its `currentPhase` and however long its phase has not moved" in item
    assert "item 5's recency test does not apply" in item
    assert "Step 2's pre-flight table" in item and "`held by an innovate run (<status>)`" in item
    assert "`/innovate REQ-xxx --release`" in item
    table = _section(_read("sprint/SKILL.md"), "## Sprint Pre-Flight", "```")
    rows = [line for line in table.splitlines() if "held by an innovate run" in line]
    assert len(rows) == 1, rows
    cells = [c.strip() for c in rows[0].strip("|").split("|")]
    assert cells[3] == "No", cells
    held = re.match(r"held by an innovate run \(([a-z-]+)\)", cells[4])
    assert held and held.group(1) in IV.MARK_STATUSES, cells[4]
    assert "--release" in cells[4]


def test_engine_sentences_name_the_mark():
    """BR-3: the workflow engine's preflight and the exec engine each refuse a held REQ."""
    sprint = _read("sprint/SKILL.md")
    workflow = _section(sprint, "**If the engine is `workflow`:**", "**If the engine is `exec`:**")
    found = [s for s in _sentences(workflow) if "`innovate`" in s]
    assert len(found) == 1, found
    assert found[0].startswith("The preflight excludes a REQ held by a bake-off")
    assert _mark_names(found[0]) == set(IV.MARK_STATUSES)
    assert "whatever its phase's age" in found[0]
    exec_text = _read("sprint/references/exec-engine.md")
    launch = _section(exec_text, "## Launch", "## Dashboard")
    found = [s for s in _sentences(launch) if "`innovate`" in s]
    assert len(found) == 1, found
    assert "before launch, a REQ held by a bake-off" in found[0]
    assert _mark_names(found[0]) == set(IV.MARK_STATUSES)
    assert "whatever its phase's age" in found[0]


# --------------------------------------------------------------------------- the state file

def test_state_schema_paragraph_names_the_statuses():
    text = _read("proceed/phases-state.md")
    para = _section(text, "`innovate` is optional and additive (REQ-741)", "\n\n")
    one_of = _section(para, "Its `status` is one of", ".")[len("Its `status` is one of"):]
    assert re.findall(r"`([a-z-]+)`", one_of) == list(IV.STATUSES)
    mark = [s for s in _sentences(para) if s.startswith("The bake-off's mark")]
    assert len(mark) == 1 and _mark_names(mark[0]) == set(IV.MARK_STATUSES), mark
    assert "primary-path copy" in para and "Absent means no bake-off." in para
    assert "`record-harness --fresh` never clears it" in para
    assert IV.KEY not in IV.RO.RUN_KEYS


def test_rules_3b_3c_order_and_keys(tmp_path):
    """BR-19, AC-16: 3a, 3b and 3c run directly from 3 to 4, rules 7 and 8 are still the
    exec prompt's anchors, and rule 3b is what `innovate.py rewind` writes."""
    numbers = [m.group(1) for m in re.finditer(r"^(\d+[a-z]?)\. \*\*", _gate_protocol(), re.M)]
    at = numbers.index("3")
    assert numbers[at:at + 5] == ["3", "3a", "3b", "3c", "4"], numbers
    assert numbers.count("7") == 1 and numbers.count("8") == 1
    state_text = _read("proceed/phases-state.md")
    for old, _new in ep._STATE_PAIRS:
        assert old in state_text, old[:60]
    assert _rule("7").startswith("7. **Per-repo writes during Phases 6–8**")
    assert _rule("8").startswith("8. **On completion**")

    rule = _rule("3b")
    assert "the `rewind` verb of `tools/delegate/innovate.py`" in rule and "`innovate.status` is `in-progress`" in rule
    assert "trims `completedPhases` to `[0]` and sets `currentPhase` to `1`" in rule
    assert "`specAttack` and `validateAttempts.phase1`" in rule
    assert "`innovate.rewinds`" in rule and "`validatePhase1`" in rule
    entry = re.search(r'\{ "event": "innovate-rewind"[^}]*\}', rule)
    assert entry, rule

    spec_dir = tmp_path / ".adlc" / "specs" / "REQ-901-thing"
    spec_dir.mkdir(parents=True)
    state = spec_dir / "pipeline-state.json"
    state.write_text(json.dumps({
        "req": "REQ-901", "completed": False, "currentPhase": 2, "completedPhases": [0, 1],
        "phaseHistory": [{"phase": 0, "name": "Create Worktree", "completedAt": "2026-12-15T00:00:00Z"}],
        "specAttack": {"status": "ran", "stage": "done"}, "validateAttempts": {"phase1": 2},
        "innovate": {"version": 1, "status": "in-progress", "stage": "gate", "run": 1, "pending": None,
                     "halts": {}, "rewinds": [], "history": []}}))
    assert IV.main(["rewind", "--state", str(state), "--reason", "spec-changed"]) == 0
    after = json.loads(state.read_text())
    assert after["completedPhases"] == [0] and after["currentPhase"] == 1
    event = after["phaseHistory"][-1]
    assert event["event"] == "innovate-rewind"
    assert set(event) == _named_keys(entry.group(0)), (sorted(event), entry.group(0))
    assert "specAttack" not in after and "phase1" not in after["validateAttempts"]
    moved = after["innovate"]["rewinds"][-1]
    assert moved["specAttack"] == {"status": "ran", "stage": "done"} and moved["validatePhase1"] == 2

    ship = rule3c = _rule("3c")
    ship = rule3c[rule3c.index("At the ship"):]
    assert "its `ship` verb" in ship and "the `prepare-teams` verb of `tools/delegate/innovate.py`" in rule3c
    assert "appends `2`, `3` and `4` to the REQ's `completedPhases`" in ship
    assert "`innovate: { run, stance, head }`" in ship
    assert "sets `currentPhase` to `5`" in ship
    assert "never the report commit" in ship


def test_rule_3c_names_seed_keys():
    """BR-12: rule 3c names every key `seed_state` writes (`SEED_KEYS`), the keys it never
    writes, and the seeded event exactly as `seed_state` records it."""
    rule = _rule("3c")
    seeded = rule[:rule.index("At the ship")]
    tokens = set(re.findall(r"`([^`]+)`", seeded))
    for key in IV.SEED_KEYS:
        assert any(t == key or t.startswith(key + ".") for t in tokens), key
    never = _section(seeded, "It holds no", ".")
    absent = set(re.findall(r"`([A-Za-z]+)`", never))
    # `prCreatedAt` is not named: the exec prompt holds its one delivered mention to Step 0
    # (test_req726_outside_fence_commands, LESSON-925); "other PR key" covers it.
    assert absent == {"prNumber", "prUrl", IV.KEY}, absent
    assert "or other PR key" in never
    assert not absent & set(IV.SEED_KEYS)
    assert "`completedPhases` `[0, 1]`, `currentPhase` `2`" in seeded

    req_state = {
        "req": "REQ-901", "integrationBranch": "main", "branch": "feat/REQ-901-thing",
        "prNumber": 7, "prUrl": "https://example.invalid/7", "harness": {"version": "1", "sha": "abc"},
        "specAttack": {"status": "ran", "stage": "done"}, "validateAttempts": {"phase1": 1},
        "lessons": {"step0": {"lessons": []}, "tasks": {}},
        "completedPhases": [0, 1], "currentPhase": 2,
        "phaseHistory": [{"phase": 1, "name": "Validate Spec", "completedAt": "2026-12-15T00:00:00Z"}],
        "repos": {"web": {"primary": True, "path": "/abs/web", "worktree": "/abs/web/.worktrees/REQ-901",
                          "branch": "feat/REQ-901-thing", "integrationBranch": "main"}},
    }
    seed = IV.seed_state(req_state, "REQ-901", 1, "minimal", "innovate/REQ-901-thing/r1/minimal",
                         "/abs/team", "0" * 40)
    assert set(seed) <= set(IV.SEED_KEYS)
    assert not {"prNumber", "prUrl", "prCreatedAt", IV.KEY} & set(seed)
    assert seed["completedPhases"] == [0, 1] and seed["currentPhase"] == 2
    entry = re.search(r'\{ "event": "innovate-seeded"[^}]*\}', seeded)
    assert entry, seeded
    assert seed["phaseHistory"][-1]["event"] == "innovate-seeded"
    assert set(seed["phaseHistory"][-1]) == _named_keys(entry.group(0))

    written = set(_EVENT_RE.findall(_read("tools/delegate/innovate.py")))
    named = set(_EVENT_RE.findall(_rule("3b") + "\n" + rule))
    assert {"innovate-rewind", "innovate-seeded"} <= written
    assert named == {"innovate-rewind", "innovate-seeded"} and named <= written


# --------------------------------------------------------------------------- /status

def _bake_off_fence():
    section = _section(_read("status/SKILL.md"), "#### Bake-offs", "\n#### ")
    found = re.findall(r"```bash\n(.*?)\n```", section, re.S)
    assert len(found) == 1, found
    return section, found[0]


def _run_fence(body, cwd):
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=ROOT)
    return subprocess.run(["sh", "-c", body], cwd=str(cwd), env=env, capture_output=True,
                          text=True, timeout=120)


def test_status_bake_offs_fence(tmp_path):
    """BR-23, AC-18: the fence prints `innovate.py status`'s own lines for each state file
    with an `innovate` key, and nothing at all when there is none (the benign path)."""
    section, body = _bake_off_fence()
    assert 'command python3 -E "$ADLC_TOOLKIT_ROOT/tools/delegate/innovate.py" status --state "$f"' in body
    assert "find .adlc/specs -mindepth 2 -maxdepth 2 -name pipeline-state.json -type f" in body
    assert not re.search(r"^\s*for \w+ in ", body, re.M)
    for stage in IV.STAGES:
        assert "`%s`" % stage in _section(section, "- **Stage**", "\n- **"), stage
    assert re.findall(r"`([a-z-]+)`", _section(section, "- **Status**", ". Either")) == list(IV.STATUSES)
    pending = re.findall(r"`([a-z0-9-]+)`", _section(section, "- **Pending**", "\n- **"))
    assert pending == list(IV.HALT_KEYS)
    entries = _section(section, "- **Entries**", "\n\n")
    for state in IV.ENTRY_STATES:
        assert "`%s`" % state in entries, state
    status_mark = [s for s in _sentences(section) if "bake-off's mark" in s]
    assert status_mark and all(_mark_names(s) == set(IV.MARK_STATUSES) for s in status_mark)

    specs = tmp_path / ".adlc" / "specs"
    plain = specs / "REQ-900-plain"
    plain.mkdir(parents=True)
    (plain / "pipeline-state.json").write_text('{"req": "REQ-900", "completed": false}\n')
    broken = specs / "REQ-902-broken"
    broken.mkdir()
    (broken / "pipeline-state.json").write_text("{not json")
    result = _run_fence(body, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "" and result.stderr == ""

    bake = specs / "REQ-901-bake"
    bake.mkdir()
    record = {"version": 1, "status": "in-progress", "stage": "mechanical", "run": 2, "pending": None,
              "halts": {}, "rewinds": [], "history": [],
              "stances": [{"name": "minimal", "directive": "d"}, {"name": "ideal", "directive": "d"},
                          {"name": "invert", "directive": "d"}],
              "entries": {"minimal": {"state": "surviving"},
                          "ideal": {"state": "eliminated", "eliminationReason": "acceptance-failed"}}}
    (bake / "pipeline-state.json").write_text(json.dumps({"req": "REQ-901", IV.KEY: record}))
    result = _run_fence(body, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout == "\n".join(IV.status_lines(record, "REQ-901")) + "\n"
    assert result.stdout.splitlines() == ["REQ-901 r2 in-progress, stage mechanical",
                                          "  minimal: surviving",
                                          "  ideal: eliminated (acceptance-failed)",
                                          "  invert: not started"]


# --------------------------------------------------------------------------- the exec set

def test_exec_set_unchanged():
    """ADR-7: no edit pulls the innovate skill or its agents into the exec file set, and the
    set still covers the delivered text exactly (both directions), so the census goldens and
    the exec prompt see no new file."""
    pipe = ep.pipeline_prompt(ROOT, ROOT, "REQ-901", "feat/REQ-901-thing", "/abs/repo",
                              "/abs/repo/.worktrees/REQ-901").decode("utf-8")
    close = ep.closeout_prompt(ROOT, "REQ-901", "chore/REQ-901-close-out", "/abs/co",
                               "EVIDENCE").decode("utf-8")
    assert fc.coverage_problems(ROOT, [pipe, close]) == []
    named = fc.named_closure(ROOT, [pipe, close])
    for rel in INNOVATE_ONLY:
        assert rel not in named and rel not in fc.EXEC_FILES, rel
    assert "status/SKILL.md" not in fc.EXEC_FILES
    assert "sprint/references/exec-engine.md" not in named
    agents = sorted(set(fc.agent_names(ROOT)) | {"tester", "comparator"})
    for rel in fc.PIPELINE_FILES:
        found = fc.invoked_files(_read(rel), agents)
        assert not found & set(INNOVATE_ONLY), (rel, found)
        assert not [f for f in found if f.startswith("innovate/")], (rel, found)
