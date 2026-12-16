"""REQ-723 TASK-308 — `/proceed`'s skill text for the Phase-5 arbiter.

`tools/delegate/arbiter.py` and the agent are tested where they live. These tests pin what
only the skill text can get wrong: that `proceed/SKILL.md` points at each section of the
companion from the step that runs it, that Step B states the proposed declines before one
fresh arbiter is dispatched with the Phase-5 LessonSet, that the dispatch paragraph's inline
arm never arbitrates, that subagent mode and a harness with no subagents record a skip and
decline nothing, that the Contract's fifth halt is solo-only, that the lite lane is untouched,
and that every fence says when it runs and routes through the exec fence runner.

Where the text names a command, the fence is extracted from the real file and run against the
real tool, so a spelling the CLI does not accept fails here rather than in a pipeline
(LESSON-019). Each detector the assertions lean on is also shown to fire on a planted input
(LESSON-404).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
CHECK = REPO_ROOT / "tools" / "lint-skills" / "check.py"
ADLC_DIR = REPO_ROOT / "tools" / "adlc"

_spec = importlib.util.spec_from_file_location("lint_check_arbiter", CHECK)
_check = importlib.util.module_from_spec(_spec)
sys.modules["lint_check_arbiter"] = _check
_spec.loader.exec_module(_check)

if str(ADLC_DIR) not in sys.path:
    sys.path.insert(0, str(ADLC_DIR))
import exec_prompt as ep  # noqa: E402
import fence_census as fc  # noqa: E402

COMPANION = "proceed/phases-arbiter.md"
ROOT_LINE = _check.TOOLKIT_ROOT_LINE
ARBITER = 'command python3 -E "$ADLC_TOOLKIT_ROOT/tools/delegate/arbiter.py" '
SCOPE_DECLINES = ARBITER + "scope --state '<state>' --pass 1 --declines '<declines-file>'"
SCOPE = ARBITER + "scope --state '<state>' --pass '<pass>'"
FAMILY = ('family=$(command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" harness family '
          "2>/dev/null) || family=unknown")
RECORD = (ARBITER + "record --state '<state>' --worktree '<worktree>' --pass '<pass>' "
          "--input '<reply-file>' --arbiter-family \"$family\"")
SKIP_SUBAGENT = ARBITER + "skip --state '<state>' --pass 1 --reason subagent-mode"
SKIP_NO_SUBAGENTS = ARBITER + "skip --state '<state>' --pass '<pass>' --reason no-subagents"
CHECK_FENCE = ARBITER + "check --state '<state>'"
PR_SECTION = ARBITER + "pr-section --state '<state>'"
FENCE_LAST_LINES = [SCOPE_DECLINES, SCOPE, RECORD, SKIP_SUBAGENT, SKIP_NO_SUBAGENTS,
                    CHECK_FENCE, PR_SECTION]


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _between(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, start
    head = text.index(start)
    return text[head:text.index(end, head)]


def _fences(text: str) -> list[str]:
    """Bodies of the shell fences in ``text``, indentation dropped, in order."""
    out, body, inside = [], [], False
    for line in text.splitlines():
        stripped = line.strip()
        if not inside and re.fullmatch(r"```(sh|bash|shell)", stripped):
            inside, body = True, []
        elif inside and stripped == "```":
            inside = False
            out.append("\n".join(body))
        elif inside:
            body.append(stripped)
    return out


def _fence_ending(text: str, last: str) -> str:
    found = [f for f in _fences(text) if f.splitlines()[-1] == last]
    assert len(found) == 1, (last, len(found))
    return found[0]


def _section(heading: str, text: str | None = None) -> str:
    """One `## ` section of the companion, from its heading to the next."""
    text = _read(COMPANION) if text is None else text
    lines = text.split("\n")
    [start] = [i for i, ln in enumerate(lines) if ln.startswith(heading)]
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
               len(lines))
    return "\n".join(lines[start:end])


def _phase5() -> str:
    return _between(_read("proceed/SKILL.md"), "### Phase 5: Verify", "### Phase 6:")


def _sq(value: str) -> str:
    """A value as one single-quoted shell literal (conventions.md, REQ-666 BR-1)."""
    return "'" + value.replace("'", "'\\''") + "'"


def _run_fence(body: str, values: dict, tmp_path: Path):
    """Run a fence as the model would: each ``'<name>'`` stub replaced by its value, under
    ``sh``, from a directory with no vendored partials, on this checkout."""
    for name, value in values.items():
        body = body.replace("'<%s>'" % name, _sq(value))
    assert not re.search(r"'<[A-Za-z-]+>'", body), body
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    run_dir = tmp_path / "cwd"
    run_dir.mkdir(exist_ok=True)
    env = {"HOME": str(home), "USER": os.environ.get("USER", "adlc"),
           "LOGNAME": os.environ.get("LOGNAME", "adlc"), "PATH": os.environ["PATH"],
           "TMPDIR": str(tmp_path), "CLAUDE_PLUGIN_ROOT": str(REPO_ROOT),
           "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["sh", "-c", body], cwd=run_dir, env=env, capture_output=True,
                          text=True, timeout=120)


def _git_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", HOME=str(path.parent))
    (path / "app.py").write_text("def f(x):\n    if not x: return None\n    return x[0]\n",
                                 encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                  "commit", "-q", "-m", "init"]):
        subprocess.run(["git", "-C", str(path), *args], check=True, env=env,
                       capture_output=True)
    return path


CRIT = {"severity": "Critical", "file": "app.py", "line": 3, "title": "index error on empty input",
        "class": "missing-guard", "fixed": False}
MUST = {"severity": "Major", "file": "app.py", "line": 1, "title": "no type check",
        "class": "missing-validation", "fixed": False, "mustFix": True}
MINOR = {"severity": "Minor", "file": "app.py", "line": 1, "title": "terse name",
         "class": "naming", "fixed": False}
NIT = {"severity": "Nit", "file": "app.py", "title": "trailing space", "class": "style",
       "fixed": False}


def _state(path: Path, findings=None) -> Path:
    data = {}
    if findings is not None:
        data["verify"] = {"loops": 0, "findings": findings, "consolidatedAt": "2026-12-03T00:00:00Z"}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# --- pointer lines ---------------------------------------------------------------

def test_skill_md_points_at_each_section():
    """SKILL.md holds pointer lines only, each in the step that runs its section, and stays
    under the 500-line budget."""
    skill = _read("proceed/SKILL.md")
    assert len(skill.splitlines()) < _check.SKILL_LINE_BUDGET
    assert "arbiter.py" not in skill, "the fences live in the companion"
    phase5 = _phase5()
    step_b = _between(phase5, "**Step B — Consolidate**", "**Step C — Fix in one pass**")
    assert ('Read `proceed/phases-arbiter.md` and follow it before you continue. Run its '
            '"Step B" now' in step_b)
    assert step_b.index("Record the consolidation") < step_b.index("phases-arbiter.md")
    step_c = _between(phase5, "**Step C — Fix in one pass**", "**Step D — Re-verify")
    assert '(`proceed/phases-arbiter.md` "Step C")' in step_c
    step_d = _between(phase5, "**Step D — Re-verify (conditional)**",
                      "**Record the fixes (REQ-648 BR-4)**")
    assert '(`proceed/phases-arbiter.md` "Step D")' in step_d
    sub = _between(phase5, "**Subagent mode** — sequential inline review:", "**Step B — Consolidate**")
    assert '`proceed/phases-arbiter.md` "Subagent mode" once' in sub
    phase6 = _between(skill, "### Phase 6: Create Pull Request(s)", "### Phase 7:")
    assert '(`proceed/phases-arbiter.md` "Phase 6")' in phase6
    assert phase6.index("phases-arbiter.md") < phase6.index("Push each touched repo")
    # Every section a pointer names exists in the companion.
    for heading in ("## Step B", "## Step C", "## Step D", "## Subagent mode", "## Phase 6"):
        assert _section(heading)


# --- BR-1 ------------------------------------------------------------------------

def test_one_fresh_arbiter_dispatch():
    """BR-1: one fresh arbiter per REQ per pass, covering every touched repo, never the
    orchestrator, a panel member or an inline checklist; pass 2 is the only other dispatch."""
    step_b = _flat(_section("## Step B"))
    for words in ("**Dispatch one fresh `arbiter` agent** for the REQ (BR-1), once, covering "
                  "every touched repo: never the orchestrating session, never a panel member, "
                  "and never a checklist read in your own context",
                  "before Step C fixes anything"):
        assert words in step_b, words
    text = _read(COMPANION)
    sentence, _ = _check.load_dispatch_sentence(REPO_ROOT)
    stop, _ = _check.load_dispatch_stop(REPO_ROOT)
    mentions, _ = _check.dispatch_mentions(text, _check.load_agent_names(REPO_ROOT), sentence, stop)
    assert [m.agent for m in mentions] == ["arbiter"], "exactly one dispatch, in Step B"
    step_d = _flat(_section("## Step D"))
    assert "Pass 2 runs once" in step_d
    assert "**Run Step B items 3 to 5 with `<pass>` 2**" in step_d
    assert "There is no further re-verify and no pass 3." in step_d
    assert "There is no pass 3 (BR-10)." in _flat(text)


# --- BR-2 ------------------------------------------------------------------------

def test_step_b_names_proposed_declines_before_dispatch(tmp_path):
    """BR-2: the fixer states its proposed declines before the scope, and the scope before
    the dispatch; a deferral, a Nit and an Info never reach the arbiter; an empty scope
    dispatches nothing."""
    section = _section("## Step B")
    flat = _flat(section)
    assert ("**State your proposed declines** (BR-2), now, before anything is dispatched."
            in flat)
    scope = section.index(SCOPE_DECLINES)
    dispatch = section.index("**Dispatch one fresh `arbiter` agent**")
    assert section.index("State your proposed declines") < scope < dispatch
    for words in ("It is a proposal the arbiter judges, never a decline by itself",
                  "A Minor you mean to defer as a significant refactor (Step C item 2), a Nit "
                  "you mean to skip (item 3) and an Info are not declines",
                  "nothing is in scope, so nothing is dispatched (BR-2)",
                  "Never write the file through a heredoc"):
        assert words in flat, words
    skill_b = _between(_phase5(), "**Step B — Consolidate**", "**Step C — Fix in one pass**")
    assert "you state the findings you propose to decline" in skill_b

    # The fences, run against the real CLI: blocking findings and a proposed decline are in
    # scope, a Nit is not; with nothing blocking and nothing proposed, no scope at all.
    state = _state(tmp_path / "pipeline-state.json", [CRIT, MUST, MINOR, NIT])
    decl = tmp_path / "arbiter-declines-pass-1.json"
    decl.write_text(json.dumps([{"file": "app.py", "title": "Terse  Name",
                                 "reason": "app.py:1 names it f by convention"}]),
                    encoding="utf-8")
    fence = _fence_ending(section, SCOPE_DECLINES)
    proc = _run_fence(fence, {"state": str(state), "declines-file": str(decl)}, tmp_path)
    assert proc.returncode == 0, proc.stderr
    scoped = json.loads(proc.stdout)
    assert [(f["ref"], f["title"], "proposedDecline" in f) for f in scoped["findings"]] == [
        ("F1", CRIT["title"], False), ("F2", MUST["title"], False), ("F3", MINOR["title"], True)]
    assert _load(state)["arbiter"]["passes"][0]["status"] == "pending"

    # Must fire: a decline that names no recorded finding is refused, not scoped.
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"file": "app.py", "title": "never raised", "reason": "x"}]),
                   encoding="utf-8")
    other = _state(tmp_path / "other.json", [CRIT])
    proc = _run_fence(fence, {"state": str(other), "declines-file": str(bad)}, tmp_path)
    assert proc.returncode == 2 and "matches no verify finding" in proc.stderr

    empty = _state(tmp_path / "empty.json", [MINOR, NIT])
    proc = _run_fence(_fence_ending(section, SCOPE), {"state": str(empty), "pass": "1"}, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"findings": []}
    assert proc.stderr.splitlines() == ["/proceed: arbiter skipped (pass 1): no-blocking-findings"]
    assert "/proceed: arbiter skipped (pass 1): no-blocking-findings" in flat


# --- BR-15 / AC-15 -------------------------------------------------------------------

PROMPT_PARTS = (
    "**the scope**: the JSON line item 2 printed, verbatim",
    "its worktree path, its changed-file list and its diff against `origin/<integrationBranch>`",
    "every numbered `BR-n` line and the `## Acceptance Criteria` list",
    "**the Phase-5 LessonSet's loaded text**: the same set the six Step A agents received "
    "(REQ-647 BR-3)",
    "a lesson may be named in a `reason` but is never evidence (BR-15)",
)


def _prompt_missing(section: str) -> list[str]:
    flat = _flat(section)
    return [part for part in PROMPT_PARTS if part not in flat]


def test_dispatch_prompt_carries_lesson_set():
    """BR-15 / AC-15 (with BR-1's prompt): the arbiter's prompt carries the scope, every
    touched repo's diff against `origin/<integrationBranch>` and changed files, the spec's BRs
    and ACs, and the same Phase-5 LessonSet the panel received, which is never evidence."""
    section = _section("## Step B")
    assert _prompt_missing(section) == []
    item = _between(section, "**Dispatch one fresh `arbiter` agent**", "4. **Write its reply")
    assert "Do not hand it the panel's own reports, the `<cross-family-findings>` blocks" in _flat(item)
    agent = _flat(_read("agents/arbiter.md"))
    assert "**The Phase-5 LessonSet**: the same lessons the review panel received" in agent
    assert "A lesson id (`LESSON-…`) is never evidence." in agent
    # Must fire: the prompt without its lesson set is named.
    planted = section.replace("**the Phase-5 LessonSet's loaded text**", "**the lessons**")
    assert planted != section and _prompt_missing(planted) == [PROMPT_PARTS[3]]


# --- BR-9 / AC-7 ---------------------------------------------------------------------

def test_subagent_mode_records_skip(tmp_path):
    """BR-9 / AC-7: subagent mode records `skipped` / `subagent-mode` with one stderr line,
    sends nothing, declines nothing, and fixes every Critical and must-fix Major."""
    sub = _between(_phase5(), "**Subagent mode** — sequential inline review:", "**Step B — Consolidate**")
    assert ("it records the arbiter `skipped` / `subagent-mode`, so Step C declines nothing and "
            "fixes every Critical and must-fix Major") in sub
    runner = _read("agents/pipeline-runner.md")
    checklists = _flat(_between(runner, "## Phase 5 Inline Review Checklists",
                                "**Then the diff digest (REQ-744"))
    for words in ('`proceed/phases-arbiter.md` "Subagent mode" once',
                  "`skipped` / `subagent-mode` for pass 1", "So you decline nothing",
                  "there is no dispute halt"):
        assert words in checklists, words
    assert ("Then fix every Critical and must-fix Major inline (none is declined: the arbiter "
            "did not run)") in runner
    section = _section("## Subagent mode")
    assert "Step C declines nothing and fixes every Critical and must-fix Major" in _flat(section)
    fence = _fence_ending(section, SKIP_SUBAGENT)
    assert fence.splitlines()[0] == ROOT_LINE

    state = _state(tmp_path / "pipeline-state.json")
    proc = _run_fence(fence, {"state": str(state)}, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == ""
    assert proc.stderr.splitlines() == ["/proceed: arbiter skipped (pass 1): subagent-mode"]
    [entry] = _load(state)["arbiter"]["passes"]
    assert (entry["pass"], entry["status"], entry["reason"]) == (1, "skipped", "subagent-mode")
    before = state.read_bytes()
    again = _run_fence(fence, {"state": str(state)}, tmp_path)
    assert again.returncode == 0 and state.read_bytes() == before, "one recorded reason"

    # Declines nothing: Phase 6's binding check refuses a decline, and passes a fix.
    check = _fence_ending(_section("## Phase 6"), CHECK_FENCE)
    data = _load(state)
    data["verify"] = {"loops": 0, "findings": [dict(CRIT, disposition="declined",
                                                    declineReason="app.py:2 guards it")]}
    state.write_text(json.dumps(data), encoding="utf-8")
    proc = _run_fence(check, {"state": str(state)}, tmp_path)
    assert proc.returncode == 1, (proc.stdout, proc.stderr)
    assert proc.stdout.startswith("arbiter finding declined without an arbiter refutation")
    data["verify"]["findings"] = [dict(CRIT, fixed=True, disposition="fixed")]
    state.write_text(json.dumps(data), encoding="utf-8")
    proc = _run_fence(check, {"state": str(state)}, tmp_path)
    assert proc.returncode == 0 and proc.stdout.strip() == "arbiter verdicts: none outstanding"


# --- BR-16 / AC-18 -------------------------------------------------------------------

def _lite_names_arbiter(texts: list[str]) -> list[int]:
    return [i for i, text in enumerate(texts) if re.search(r"(?i)arbiter", text)]


def test_lite_lane_has_no_arbiter():
    """BR-16 / AC-18: the lite lane's text names no arbiter step: its companion, SKILL.md's
    lite note in Phase 5, the runner's lite paragraph; the companion says it is full-lane only."""
    lite = _read("proceed/phases-lite.md")
    note = _between(_phase5(), "**Lite lane:** none of the rest of this phase runs",
                    "**Cross-family reviewer (REQ-722).**")
    runner = _read("agents/pipeline-runner.md")
    runner_lite = _between(runner, "**On the lite lane** none of the checklists above run",
                           "## Phase 8")
    texts = [lite, note, runner_lite]
    assert _lite_names_arbiter(texts) == []
    assert "## Arbiter" not in lite
    assert ("**Full lane only:** on the lite lane none of it runs, and a lite run writes no "
            "`arbiter` record (BR-16)") in _flat(_read(COMPANION))
    # Must fire: an arbiter step planted in the lite companion is named.
    assert _lite_names_arbiter([lite + "\nRun the arbiter.\n", note]) == [0]


# --- BR-17 ---------------------------------------------------------------------------

def test_inline_arm_never_arbitrates(tmp_path):
    """BR-17: the dispatch carries conventions.md's canonical paragraph (the lint's
    requirement, and its agent-name rule), then says its inline arm is never used for the
    arbiter: a harness that cannot dispatch records `no-subagents` instead."""
    sentence, _ = _check.load_dispatch_sentence(REPO_ROOT)
    stop, _ = _check.load_dispatch_stop(REPO_ROOT)
    names = _check.load_agent_names(REPO_ROOT)
    assert "arbiter" in names
    text = _read(COMPANION)
    step_b = _section("## Step B")
    flat = _flat(step_b)
    assert sentence in flat
    override = flat[flat.index(sentence) + len(sentence):]
    for words in ("**For the arbiter, the paragraph's inline arm never applies (BR-17).**",
                  "dispatch `arbiter` or `adlc:arbiter`, whichever the Agent tool lists",
                  "do not read `agents/arbiter.md` as a checklist and do not judge the scope "
                  "yourself, because an inline arbiter is the session judging its own work",
                  '"A harness that cannot dispatch the arbiter"'):
        assert words in override, words
    assert _check.check_dispatch_fallback(text, COMPANION, sentence, names, stop=stop) == []
    # Must fire: without the paragraph the lint names the step.
    planted = "\n".join(ln for ln in text.splitlines() if ln.strip() != sentence)
    assert planted != text
    [finding] = _check.check_dispatch_fallback(planted, COMPANION, sentence, names, stop=stop)
    assert "`arbiter` agent" in finding.message

    agent = _read("agents/arbiter.md")
    assert re.search(r"(?m)^tools: Read, Grep, Glob$", agent)
    assert "This file is never run inline." in agent

    section = _section("## A harness that cannot dispatch the arbiter")
    assert "never run inline (BR-17)" in _flat(section)
    fence = _fence_ending(section, SKIP_NO_SUBAGENTS)
    state = _state(tmp_path / "pipeline-state.json", [CRIT])
    scope = _fence_ending(step_b, SCOPE)
    assert _run_fence(scope, {"state": str(state), "pass": "1"}, tmp_path).returncode == 0
    proc = _run_fence(fence, {"state": str(state), "pass": "1"}, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr.splitlines() == ["/proceed: arbiter skipped (pass 1): no-subagents"]
    [entry] = _load(state)["arbiter"]["passes"]
    assert (entry["status"], entry["reason"], len(entry["scope"])) == ("skipped", "no-subagents", 1)


# --- the fences --------------------------------------------------------------------

def _fences_without_when(text: str) -> list[int]:
    """1-based fences whose text just before them does not say that they do not run on
    reading the file and what they need first (LESSON-899)."""
    blocks = re.split(r"```sh\n.*?```", text, flags=re.S)
    missing = []
    for n, before in enumerate(blocks[:-1], start=1):
        tail = " ".join(before[-600:].split())
        if ("does not run on reading this file" not in tail
                or not re.search(r"(?i)\bit needs\b", tail)):
            missing.append(n)
    return missing


def test_every_fence_says_when_it_runs():
    """LESSON-899: each fence says beside it that it does not run on reading the file and
    what it needs first; each starts with the root line and ends with its one call."""
    text = _read(COMPANION)
    assert "**No fence here runs on reading this file.**" in text
    fences = _fences(text)
    assert [f.splitlines()[-1] for f in fences] == FENCE_LAST_LINES
    assert all(f.splitlines()[0] == ROOT_LINE for f in fences)
    assert _fence_ending(text, RECORD).splitlines()[1] == FAMILY
    assert _fences_without_when(text) == []
    # Must fire: the record fence with its sentence removed is named.
    planted = text.replace("5. **Record the verdicts.** This fence does not run on reading this "
                           "file.", "5. **Record the verdicts.**", 1)
    assert planted != text
    assert _fences_without_when(planted) == [3]


def test_fences_route_through_the_runner_on_every_exec_adapter():
    """An exec run reads the companion (PIPELINE_SOURCES), may meet the agent it names
    (EXEC_AGENTS), and runs each fence through `fence-run`: every one routes `runner`."""
    assert COMPANION in ep.PIPELINE_SOURCES
    assert "arbiter" in fc.EXEC_AGENTS and "agents/arbiter.md" in fc.EXEC_FILES
    adapters = fc.exec_adapters(str(REPO_ROOT))
    assert {a.name for a in adapters} >= {"claude", "codex"}
    for adapter in adapters:
        mine = [r for r in fc.census(str(REPO_ROOT), adapter) if r["id"].startswith(COMPANION)]
        assert len(mine) == len(FENCE_LAST_LINES), adapter.name
        assert {r["route"] for r in mine} == {"runner"}, (adapter.name, mine)


def test_arbiter_placeholders_admit_only_their_own_values(tmp_path):
    """The three closed placeholders the fences add: must-fire and must-not-fire (LESSON-906).
    A path outside the working directory must be the one file name a REQ's spec directory
    may hold for it."""
    spec_dir = "/abs/repo/.adlc/specs/REQ-723-phase-5-arbiter/"
    cwd = str(tmp_path)
    ph = fc.PLACEHOLDERS["pass"]
    assert [v for v in ("1", "2") if ph.check(v) is None] == ["1", "2"]
    assert all(ph.check(v) is not None for v in ("0", "3", "12", "-1", "", "1 "))
    for key, good, bad in (
            ("declines-file", ("arbiter-declines-pass-1.json",),
             ("arbiter-declines-pass-2.json", "pipeline-state.json", "arbiter-pass-1.json")),
            ("reply-file", ("arbiter-pass-1.json", "arbiter-pass-2.json"),
             ("arbiter-pass-3.json", "pipeline-state.json", "requirement.md"))):
        ph = fc.PLACEHOLDERS[key]
        for name in good:
            assert ph.check(spec_dir + name) is None, (key, name)
            assert ph.check_scope(spec_dir + name, cwd) is None, (key, name)
        for name in bad:
            assert ph.check_scope(spec_dir + name, cwd) is not None, (key, name)
        assert ph.check(spec_dir + "../x/" + good[0]) is not None, key
        assert ph.check("-" + good[0]) is not None, key
        inside = str(tmp_path / good[0])
        assert ph.check(inside) is None and ph.check_scope(inside, cwd) is None, key


# --- ADR-2, Step C, Phase 6 ----------------------------------------------------------

def test_reply_reaches_python_through_a_file_and_binds_step_c(tmp_path):
    """ADR-2: the reply is written by the file tool and read with `--input`, never a heredoc.
    The record fence, run on a real reply, writes the verdict before any fix; the decline
    Step C builds from a refutation passes REQ-722's check; Phase 6 accepts it and the PR
    section lists it."""
    text = _read(COMPANION)
    assert all("<<" not in f for f in _fences(text)), "no fence reads a here-document"
    item = _flat(_between(_section("## Step B"), "4. **Write its reply", "5. **Record"))
    for words in ("with your file tool (ADR-2)", "Never pass the reply through a heredoc",
                  "Do not trim it, repair its JSON or quote it"):
        assert words in item, words

    repo = _git_repo(tmp_path / "wt")
    state = _state(tmp_path / "pipeline-state.json", [CRIT, MINOR])
    step_b = _section("## Step B")
    proc = _run_fence(_fence_ending(step_b, SCOPE), {"state": str(state), "pass": "1"}, tmp_path)
    assert proc.returncode == 0 and json.loads(proc.stdout)["findings"][0]["ref"] == "F1"
    reply = tmp_path / "arbiter-pass-1.json"
    reply.write_text(json.dumps({"verdicts": [{
        "ref": "F1", "verdict": "refuted", "severity": "Critical", "evidence": ["app.py:2"],
        "reason": "The guard at app.py:2 returns before the index."}], "observations": []}),
        encoding="utf-8")
    values = {"state": str(state), "worktree": str(repo), "pass": "1", "reply-file": str(reply)}
    proc = _run_fence(_fence_ending(step_b, RECORD), values, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines()[0].startswith("F1 refuted Critical app.py:3 ")
    assert proc.stdout.splitlines()[0].endswith("evidence: app.py:2")
    [crit, _] = _load(state)["verify"]["findings"]
    assert crit["verdict"]["verdict"] == "refuted"

    # Step C: the decline reason, built as the text says, qualifies under REQ-722's check.
    step_c = _flat(_section("## Step C"))
    assert ("`refuted by the arbiter in pass <pass>: <evidence> — <reason>`" in step_c)
    assert "Never pass `verdict`" in step_c
    reason = "refuted by the arbiter in pass 1: app.py:2 — The guard at app.py:2 returns first."
    xfam = _read("proceed/phases-cross-family.md")
    decline = [f for f in _fences(xfam) if "check-decline" in f][0]
    proc = _run_fence(decline, {"declineReason": reason, "worktree": str(repo)}, tmp_path)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    data = _load(state)
    data["verify"]["findings"][0].update(disposition="declined", declineReason=reason)
    state.write_text(json.dumps(data), encoding="utf-8")

    phase6 = _section("## Phase 6")
    proc = _run_fence(_fence_ending(phase6, CHECK_FENCE), {"state": str(state)}, tmp_path)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    proc = _run_fence(_fence_ending(phase6, PR_SECTION), {"state": str(state)}, tmp_path)
    assert proc.returncode == 0 and proc.stdout.startswith("## Arbiter\n")
    assert "### Refuted findings" in proc.stdout and "app.py:2" in proc.stdout

    # A pass that ran is never re-recorded: a second reply changes nothing.
    reply.write_text(json.dumps({"verdicts": [{"ref": "F1", "verdict": "upheld",
                                               "severity": "Critical", "evidence": [],
                                               "reason": "x"}]}), encoding="utf-8")
    before = state.read_bytes()
    proc = _run_fence(_fence_ending(step_b, RECORD), values, tmp_path)
    assert proc.returncode == 0 and state.read_bytes() == before
    assert "already recorded" in proc.stderr


def test_step_c_binds_and_a_decline_needs_a_refutation():
    """BR-7: a decline exists only on a `refuted` verdict, in this companion and in REQ-722's;
    an upheld blocking finding is fixed; a skipped arbiter declines nothing."""
    step_c = _flat(_section("## Step C"))
    for words in ("A Critical or must-fix finding is fixed: never declined and never deferred.",
                  "An upheld Minor may still be deferred under item 2",
                  "`mustFix` survives only at Critical or Major",
                  "It is never declined, because a decline exists only on a refutation.",
                  "no finding is declined: every Critical and must-fix Major is fixed, and "
                  "Minor deferral and Nit skipping stay as they are (BR-9). A skip never halts.",
                  "no answer becomes a decline"):
        assert words in step_c, words
    xfam = _flat(_between(_read("proceed/phases-cross-family.md"),
                          "## Step C — every cross-family finding gets a disposition",
                          "## Step D"))
    assert "**`declined`** — only for a finding the arbiter refuted (REQ-723)" in xfam
    assert "Your own citation is not a decline: it is a proposal you send to the arbiter" in xfam
    assert "**`unresolved`** — only after arbiter pass 2" in xfam
    skill_c = _between(_phase5(), "**Step C — Fix in one pass**", "**Step D — Re-verify")
    assert "a finding is declined only on a `refuted` verdict" in skill_c
    assert "a dispute is halt #5 in a solo run only" in skill_c


def test_step_d_pass_two_is_bounded_and_records_unresolved():
    """BR-10: pass 2 follows the re-verify's own R3, judges only what it raised or kept, is
    fixed once with no re-verify, and an unfixed upheld finding is `unresolved`, not a halt."""
    step_d = _flat(_section("## Step D"))
    order = [step_d.index(w) for w in ("**Record the re-verify's list with R3**",
                                       "**Scope pass 2**", "**Run Step B items 3 to 5",
                                       "**Fix once**", "**Record the fixes**")]
    assert order == sorted(order)
    for words in ("It judges only what the re-verify newly raised or kept (BR-10).",
                  "Leave out each finding whose fix landed and that the re-verify did not "
                  "report again",
                  "`disposition: unresolved`: it does not halt",
                  "A finding item 1 left out gets its verdict back from the arbiter's record."):
        assert words in step_d, words


def test_resume_and_phase6_decide_from_state():
    """LESSON-719: a resume reads `arbiter.passes`, never whether a file exists; Phase 6's
    check runs before the push and loops back to Step C without a halt; the PR section sits
    right after the cross-family one."""
    flat = _flat(_read(COMPANION))
    assert ("decide where the arbiter is from `arbiter.passes` in the state file, never from "
            "whether a declines or reply file exists (LESSON-719)") in flat
    phase6 = _section("## Phase 6")
    assert phase6.index(CHECK_FENCE) < phase6.index(PR_SECTION)
    p6 = _flat(phase6)
    for words in ("before the push", "This is not a halt point, and no question goes to the user.",
                  "leave `currentPhase` and `completedPhases` as they are",
                  "right after the `## Cross-family review` section"):
        assert words in p6, words
    ship = _read("proceed/phases-6-8-ship.md")
    ship6 = _between(ship, "### Phase 6: Create Pull Request(s)", "### Phase 7:")
    assert ship6.index("arbiter's binding check") < ship6.index("1. For each touched repo:")
    assert (ship6.index("## Cross-family review") < ship6.index("## Arbiter")
            < ship6.index("## Reflection Notes"))


def test_state_telemetry_and_gitignore_carry_the_record():
    """BR-11 / BR-14: the state doc names the optional keys; R3 passes `mustFix` on every
    must-fix finding and never `verdict`; `--fresh` clears `arbiter`; the two files are
    gitignored beside the state file."""
    state_doc = _flat(_read("proceed/phases-state.md"))
    for words in ("`arbiter`, and a `verify` finding's `verdict`, are optional and additive "
                  "(REQ-723)", "`disposition` gains `unresolved`", "Absent means no arbiter ran",
                  "`record-harness --fresh` clears `arbiter`"):
        assert words in state_doc, words
    telemetry = _flat(_read("proceed/phases-telemetry.md"))
    for words in ("`mustFix` goes on every record, whoever raised the finding",
                  "Never pass `verdict`",
                  "`crossFamilyReview`, `arbiter` and `specAttack` an earlier run"):
        assert words in telemetry, words
    for rel in (".adlc/specs/REQ-723-phase-5-arbiter/arbiter-pass-1.json",
                ".adlc/specs/REQ-723-phase-5-arbiter/arbiter-declines-pass-1.json"):
        proc = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q", rel],
                              capture_output=True)
        assert proc.returncode == 0, rel
    init_lines = _read("init/SKILL.md").splitlines()
    assert ".adlc/specs/*/arbiter-*.json" in init_lines, "/init gitignores the arbiter files in consumer repos"


# --- REQ-740 TASK-361: the arbiter's spec mode ----------------------------------------

AGENT = "agents/arbiter.md"
SPEC_MODE_HEADING = "## Phase 1: spec findings"
#: The scope `spec_attack.py scope` prints for each proposed decline (REQ-740 architecture,
#: "`scope`"): `{"mode": "spec", "findings": [{ref, file, severity, location,
#: breakScenario, proposedDecline}]}`.
SPEC_SCOPE_FIELDS = ("ref", "file", "severity", "location", "breakScenario", "proposedDecline")
#: What the section must say, flattened. Each names a rule of the mode (BR-4, ADR-4).
SPEC_MODE_PARTS = (
    '`{"mode": "spec", "findings": [...]}`, with no `pass`',
    "`ref`: `A1`, `A2`, …",
    "Only your `refuted` verdict, with evidence that checks out, lets the decline stand.",
    "Any other verdict, a missing one, or evidence that does not check out means the spec is fixed.",
    "recorded apart from Phase 5's passes",
    "There is no diff and no pass 2. You judge the spec as committed at `HEAD`",
    "or when the spec already covers the break scenario",
    "`downgraded` is not used in this mode.",
    "so a `downgraded` verdict is applied as `upheld`",
    "`cannot-decide`: resolves to `upheld`",
    "A refutation cites lines of the spec or of a file the spec names, in the grammar under "
    '"Evidence" above, unchanged',
    "every cited line exists at `HEAD`, every entry must check out",
    'Reply with ONE JSON object in the closed shape under "Output", and nothing else',
    "Each verdict has exactly `ref` (the `A` ref, copied), `verdict`, `severity`, `evidence` and "
    "`reason`.",
    "`Critical` or `Major`, capitalised from the adversary's lowercase",
)


def _arbiter_module():
    path = REPO_ROOT / "tools" / "delegate" / "arbiter.py"
    spec = importlib.util.spec_from_file_location("arbiter_spec_mode_text", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _spec_mode_section(text: str) -> str | None:
    """The spec-mode section, from its heading line to the end of the file (it is the last
    `## ` section), or None. Only a line that is the heading counts (LESSON-404)."""
    lines = text.split("\n")
    starts = [i for i, ln in enumerate(lines) if ln == SPEC_MODE_HEADING]
    if len(starts) != 1:
        return None
    end = next((i for i in range(starts[0] + 1, len(lines)) if lines[i].startswith("## ")),
               len(lines))
    return "\n".join(lines[starts[0]:end])


def _spec_mode_missing(section: str) -> list[str]:
    flat = _flat(section)
    missing = [part for part in SPEC_MODE_PARTS if part not in flat]
    fields = re.findall(r"(?m)^- `([A-Za-z]+)`: ", _between(section, "### Input in spec mode",
                                                            "### The question"))
    if tuple(fields) != SPEC_SCOPE_FIELDS:
        missing.append("scope fields %s" % ", ".join(fields))
    return missing


def test_arbiter_spec_mode_section(tmp_path):
    """REQ-740 BR-4 (TASK-361): `agents/arbiter.md` has a Phase-1 spec-mode section that names
    the scope `spec_attack.py scope` prints (`mode: "spec"`, refs `A…`, the six finding fields),
    the question it answers, the citation grammar applied to the spec and the files it names
    at `HEAD`, and that `downgraded` is not used. Its worked reply is the arbiter's own closed
    grammar, and its citation passes the real evidence check on a committed spec."""
    text = _read(AGENT)
    section = _spec_mode_section(text)
    assert section is not None, SPEC_MODE_HEADING
    assert _spec_mode_missing(section) == []
    # The opening points a spec-mode arbiter at the section before it reads Phase 5's input.
    head = text[:text.index("## Constraints")]
    assert ('Your scope then says `"mode": "spec"`, and **Phase 1: spec findings**, at the end '
            'of this file, says what differs.') in _flat(head)
    # It is the last section, after Output, so Output's example stays the file's first json
    # fence (test_agents_render.py::test_arbiter_is_read_only reads the first one).
    assert text.index("## Output") < text.index(SPEC_MODE_HEADING)
    assert text.rstrip("\n").endswith(section.rstrip("\n"))

    # The worked reply parses to the arbiter's closed shape, with A refs and no downgrade.
    arb = _arbiter_module()
    [example] = re.findall(r"```json\n(.*?)\n```", section, re.S)
    doc = json.loads(example)
    assert set(doc) == set(arb._REPLY_KEYS)
    assert doc["verdicts"] and {v["verdict"] for v in doc["verdicts"]} <= set(arb.VERDICTS)
    for verdict in doc["verdicts"]:
        assert set(verdict) == set(arb._VERDICT_KEYS)
        assert re.fullmatch(r"A[0-9]{1,4}", verdict["ref"]), verdict["ref"]
        assert verdict["verdict"] != "downgraded"
        assert verdict["severity"] in ("Critical", "Major") and verdict["severity"] in arb.SEVERITIES
        assert len(verdict["evidence"]) <= arb.MAX_EVIDENCE and verdict["reason"]
    refuted = [v for v in doc["verdicts"] if v["verdict"] == "refuted"]
    assert refuted, "the example shows a refutation"

    # Its citation of the spec, a path under .adlc/, checks out at HEAD with the real checker.
    spec_rel = ".adlc/specs/REQ-512-export-retry/requirement.md"
    assert all(e.startswith(spec_rel + ":") for v in refuted for e in v["evidence"])
    repo = _git_repo(tmp_path / "wt")
    spec_file = repo / spec_rel
    spec_file.parent.mkdir(parents=True)
    spec_file.write_text("".join("line %d\n" % n for n in range(1, 61)), encoding="utf-8")
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", HOME=str(tmp_path))
    for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                 "commit", "-q", "-m", "spec"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env, capture_output=True)
    checker = arb.EvidenceChecker(str(repo))
    for verdict in refuted:
        assert checker.verdict(verdict["evidence"])[0], verdict["evidence"]
    # Must fire: a line past the spec's end, and a path climbing out, do not check out.
    assert not checker.verdict([spec_rel + ":61"])[0]
    assert not checker.verdict(["../" + spec_rel + ":41"])[0]

    # Must fire: a dropped rule, a renamed scope field, and a heading only mentioned in prose.
    planted = section.replace("`downgraded` is not used in this mode.", "")
    assert _spec_mode_missing(planted) == ["`downgraded` is not used in this mode."]
    planted = section.replace("- `breakScenario`: ", "- `scenario`: ")
    assert _spec_mode_missing(planted) == [
        "scope fields ref, file, severity, location, scenario, proposedDecline"]
    decoy = text.replace(SPEC_MODE_HEADING + "\n", "See **%s**.\n" % SPEC_MODE_HEADING[3:])
    assert decoy != text and _spec_mode_section(decoy) is None


#: The phrases other tests and renders pin in `agents/arbiter.md`, each as its whole line.
PINNED_LINES = (
    "- **The Phase-5 LessonSet**: the same lessons the review panel received (REQ-647).",
    "tools: Read, Grep, Glob",
)


def test_arbiter_pinned_phrases_unchanged():
    """REQ-740 AC-3 (TASK-361): the spec-mode edit leaves what is pinned byte for byte: the
    Phase-5 LessonSet line, "This file is never run inline.", the `tools:` line, and the
    finding-class block (equal to review/SKILL.md's). The rendered agent manifests, which
    record only the `tools:` line and Codex's restraint, are still in parity."""
    text = _read(AGENT)
    lines = text.split("\n")
    for line in PINNED_LINES:
        assert lines.count(line) == 1, line
    frontmatter = text.split("---", 2)[1]
    assert re.search(r"(?m)^tools: Read, Grep, Glob$", frontmatter)
    assert text.count("This file is never run inline.") == 1
    block = re.compile(r"^<!-- finding-class -->\n.*?^<!-- /finding-class -->$", re.M | re.S)
    [ours] = block.findall(text)
    [canon] = block.findall(_read("review/SKILL.md"))
    assert ours == canon

    engine = _check._import_harness_engine(REPO_ROOT)
    assert engine is not None
    _ha, hr = engine
    manifests = [r for r in hr.parity(str(REPO_ROOT)) if r[2].endswith("rendered/agents.json")]
    assert len(manifests) >= 3, manifests
    assert [r[2] for r in manifests if r[3] != "in-parity"] == []
    codex = json.loads(_read("harness/codex/rendered/agents.json"))
    assert codex["arbiter.toml"] == "restraint"
