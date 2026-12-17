"""REQ-741 TASK-375 — the BR-24 census of `/innovate`, pinned, and the AC-1 dogfood evidence.

BR-24 adds `/innovate` to every site that enumerates the toolkit's skills, found by a
census rather than from memory (LESSON-712). The sites a lint does not already hold are
pinned here, each against the real tree, never a copied list (LESSON-019, LESSON-403):

* `AGENTS.md`'s skill list and the README's Skills table each name exactly the
  plugin-root skill directories (`check._plugin_root_skill_dirs`);
* `/template-drift` Step 3d, run as written, checks every `workflows/*.workflow.js`;
* `.gitignore` and `/init` Step 5 both carry the `innovate-*.json` reply-file line;
* `/manifest`'s branch filter, run as written on real remote refs, keeps a `feat/REQ-*`
  branch and drops every `innovate/` name `innovate.py` can make (AC-32).

Each shape check is a function that returns its problems, and each has a mutated input
that must make it fire, so a check that passes on the real text is known to be able to
fail.

The last case reads the AC-1 dogfood evidence under the REQ's `dogfood-innovate/`
directory. A live run needs models and an interactive session (BR-7), so the case skips,
with its reason, while that directory is absent.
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
INNOVATE_PY = REPO_ROOT / "tools" / "delegate" / "innovate.py"
SPEC_DIR = REPO_ROOT / ".adlc" / "specs" / "REQ-741-innovate-competing-teams-engine"
DOGFOOD = SPEC_DIR / "dogfood-innovate"
REPLY_LINE = ".adlc/specs/*/innovate-*.json"

HAS_GIT = shutil.which("git") is not None
SH = shutil.which("sh")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


check = _load(CHECK_PY, "lint_check_innovate_census")
I = _load(INNOVATE_PY, "innovate_census_under_test")


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _between(text: str, start: str, end: str) -> str:
    lo = text.index(start)
    hi = text.index(end, lo + len(start))
    return text[lo:hi]


def _first_fence(section: str) -> str:
    match = re.search(r"```(?:sh|bash)\n(.*?)```", section, re.S)
    assert match, "no shell fence in the section"
    return match.group(1)


def _run_sh(script: str, cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([SH, "-c", script], cwd=str(cwd), capture_output=True, text=True,
                          env=env if env is not None else os.environ.copy(), timeout=60)


# --- every skill listed (BR-24) ---------------------------------------------------

def agents_md_skills(text: str) -> list[str]:
    section = _between(text, "## Skills\n", "\n## ")
    return re.findall(r"^- `/([a-z][a-z0-9-]*)`$", section, re.M)


def readme_skills(text: str) -> list[str]:
    lo = text.index("| Skill | Description |")
    table = text[lo:text.index("\n\n", lo)]
    return re.findall(r"^\| `/([a-z][a-z0-9-]*)` \|", table, re.M)


def skill_list_problems(agents_text: str, readme_text: str, dirs: list[str]) -> list[str]:
    problems = []
    for where, names in (("AGENTS.md skill list", agents_md_skills(agents_text)),
                         ("README Skills table", readme_skills(readme_text))):
        for name in sorted(set(dirs) - set(names)):
            problems.append("%s does not name /%s" % (where, name))
        for name in sorted(set(names) - set(dirs)):
            problems.append("%s names /%s, which is no skill directory" % (where, name))
        if len(names) != len(set(names)):
            problems.append("%s names a skill twice" % where)
    names = agents_md_skills(agents_text)
    if names != sorted(names):
        problems.append("AGENTS.md skill list is not sorted")
    return problems


def test_every_skill_listed():
    dirs = check._plugin_root_skill_dirs(REPO_ROOT)
    assert "innovate" in dirs and len(dirs) >= 18, "non-vacuity: the real skill directories"
    agents, readme = _read("AGENTS.md"), _read("README.md")
    assert skill_list_problems(agents, readme, dirs) == []
    # Must fire: the README row, or the AGENTS.md line, removed.
    no_row = "\n".join(ln for ln in readme.splitlines() if not ln.startswith("| `/innovate` |"))
    assert skill_list_problems(agents, no_row, dirs) == ["README Skills table does not name /innovate"]
    no_line = agents.replace("- `/innovate`\n", "")
    assert skill_list_problems(no_line, readme, dirs) == ["AGENTS.md skill list does not name /innovate"]


# --- /template-drift Step 3d covers every workflow (BR-24) ---------------------------

def drift_coverage_problems(skill_text: str, toolkit: Path, project: Path) -> list[str]:
    """Run Step 3d's fence, as written, in a project with an empty `.adlc/workflows/`.
    Every toolkit `*.workflow.js` and the README must be reported, and the surface
    bullet must name the glob."""
    problems = []
    surfaces = _between(skill_text, "<!-- sync-surfaces: template-drift -->", "<!-- /sync-surfaces -->")
    bullet = [ln for ln in surfaces.splitlines() if ln.startswith("- `workflow-runtime`")]
    if len(bullet) != 1 or "`.adlc/workflows/*.workflow.js`" not in bullet[0]:
        problems.append("the workflow-runtime surface bullet does not name *.workflow.js")
    fence = _first_fence(_between(skill_text, "### Step 3d", "### Step 3f"))
    env = os.environ.copy()
    env["CLAUDE_PLUGIN_ROOT"] = str(toolkit)
    proc = _run_sh(fence, project, env)
    reported = {ln.split(":", 1)[0] for ln in proc.stdout.splitlines() if ": missing" in ln}
    expected = {p.name for p in (toolkit / "workflows").glob("*.workflow.js")} | {"README.md"}
    for name in sorted(expected - reported):
        problems.append("Step 3d does not check %s" % name)
    return problems


@pytest.mark.skipif(SH is None, reason="no sh")
def test_template_drift_covers_every_workflow(tmp_path):
    workflows = sorted(p.name for p in (REPO_ROOT / "workflows").glob("*.workflow.js"))
    assert "adlc-innovate.workflow.js" in workflows and "adlc-sprint.workflow.js" in workflows
    (tmp_path / ".adlc" / "workflows").mkdir(parents=True)
    text = _read("template-drift/SKILL.md")
    assert drift_coverage_problems(text, REPO_ROOT, tmp_path) == []
    # Must fire: the hardcoded loop this change replaced.
    old = re.sub(r"\{ find .*?\| while IFS= read -r f; do\n  wf=\$\(basename \"\$f\"\)\n",
                 "for wf in adlc-sprint.workflow.js README.md; do\n", text, count=1)
    assert old != text
    assert drift_coverage_problems(old, REPO_ROOT, tmp_path) == [
        "Step 3d does not check adlc-innovate.workflow.js"]
    old_bullet = text.replace("- `workflow-runtime` — `.adlc/workflows/*.workflow.js`",
                              "- `workflow-runtime` — `.adlc/workflows/adlc-sprint.workflow.js`")
    assert old_bullet != text
    assert drift_coverage_problems(old_bullet, REPO_ROOT, tmp_path) == [
        "the workflow-runtime surface bullet does not name *.workflow.js"]


def test_workflow_lists_name_the_new_script():
    """The other workflow enumerations the census found: `/init`'s directory sketch and
    its customization line, and the README's Workflows paragraph."""
    init = _read("init/SKILL.md")
    sketch = _between(init, "  workflows/ ", "```")
    assert "adlc-innovate.workflow.js" in sketch
    assert "`.adlc/workflows/*.workflow.js`, confirm before overwriting" in init
    workflows = _between(_read("README.md"), "### Workflows\n", "\n### ")
    assert "adlc-innovate.workflow.js" in workflows


# --- the reply files are ignored (BR-24) ---------------------------------------------

def reply_line_problems(gitignore: str, init_text: str) -> list[str]:
    problems = []
    if REPLY_LINE not in gitignore.splitlines():
        problems.append(".gitignore does not carry " + REPLY_LINE)
    step5 = _between(init_text, "### Step 5: Update .gitignore", "### Step 6:")
    if REPLY_LINE not in step5.splitlines():
        problems.append("/init Step 5 does not carry " + REPLY_LINE)
    return problems


def test_reply_files_gitignored():
    gitignore, init = _read(".gitignore"), _read("init/SKILL.md")
    assert reply_line_problems(gitignore, init) == []
    # Must fire: either line removed.
    assert reply_line_problems(gitignore.replace(REPLY_LINE + "\n", ""), init) == [
        ".gitignore does not carry " + REPLY_LINE]
    assert reply_line_problems(gitignore, init.replace(REPLY_LINE + "\n", "")) == [
        "/init Step 5 does not carry " + REPLY_LINE]


@pytest.mark.skipif(not HAS_GIT, reason="git not installed")
def test_reply_files_ignored_and_records_tracked():
    """The working files the skill text names are ignored; the report and the gate
    manifest, which are committed, are not."""
    rel = SPEC_DIR.relative_to(REPO_ROOT).as_posix() + "/"
    for name in ("innovate-tester-notes.json", "innovate-attack-minimal.json",
                 "innovate-comparator.json"):
        proc = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q", rel + name],
                              capture_output=True)
        assert proc.returncode == 0, name
    for name in ("innovation-report.md", "gate-manifest.json"):
        proc = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q", rel + name],
                              capture_output=True)
        assert proc.returncode == 1, name


# --- /manifest ignores innovate/ branches (AC-32) ------------------------------------

def manifest_filters(text: str) -> tuple[str, str, str]:
    """The Step 2b block, and the branch pattern Steps 2a and 2b each extract with."""
    step2a = _between(text, "# Step 2a", "# Step 2b")
    step2b = _between(text, "# Step 2b", "# Step 2c")
    pattern = re.compile(r"grep -oE '(\^[^']*)' \| grep -oE 'REQ-")
    found_a, found_b = pattern.findall(step2a), pattern.findall(step2b)
    assert len(found_a) == 1 and len(found_b) == 1, "each step extracts the REQ id once"
    return step2b, found_a[0], found_b[0]


def _fixture_repo(root: Path, branches: list[str]) -> None:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "--allow-empty", "-m", "base"],
                   check=True, env=env)
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()
    for branch in branches:
        subprocess.run(["git", "-C", str(root), "update-ref", "refs/remotes/origin/" + branch, head],
                       check=True)


def manifest_rows(text: str, repo: Path, env: dict) -> list[str]:
    """Step 2b as written, on the repo's remote-tracking refs: the rows it keeps."""
    step2b, _, _ = manifest_filters(text)
    raw = repo / "raw.tsv"
    raw.write_text("")
    proc = _run_sh("TAB=$(printf '\\t'); raw='%s'\n%s" % (raw, step2b), repo, env)
    assert proc.returncode == 0, proc.stderr
    return [ln.split("\t")[1] for ln in raw.read_text().splitlines() if ln]


def _innovate_names() -> list[str]:
    names = []
    for run in (1, 2):
        for stance in ("gate",) + tuple(name for name, _ in I.ROSTER):
            names.append(I.branch_name("REQ-123", "x", run, stance))
    return names


@pytest.mark.skipif(not HAS_GIT or SH is None, reason="git or sh not installed")
def test_manifest_ignores_innovate_branches(tmp_path):
    text = _read("manifest/SKILL.md")
    _, pattern_a, pattern_b = manifest_filters(text)
    assert pattern_a == pattern_b == "^feat/REQ-[0-9]{3,6}-", "both steps read feat/REQ-* only"
    fixture = ["innovate/REQ-123-x/r1/gate", "innovate/REQ-123-x/r1/minimal", "feat/REQ-123-x"]
    repo = tmp_path / "repo"
    _fixture_repo(repo, fixture + _innovate_names())
    # The real filter, handed the raw refs, under the session's locale and under C
    # (LESSON-945): only the feat/ branch is kept. The benign path is the feat/ row.
    for env in (os.environ.copy(), dict(os.environ, LC_ALL="C")):
        assert manifest_rows(text, repo, env) == ["feat/REQ-123-x"]
    # With only the bake-off's branches pushed, nothing is listed.
    only = tmp_path / "only-innovate"
    _fixture_repo(only, fixture[:2] + _innovate_names())
    assert manifest_rows(text, only, os.environ.copy()) == []
    # Must fire: a filter widened past feat/ lists a bake-off branch.
    widened = text.replace("grep -oE '^feat/REQ-[0-9]{3,6}-'",
                           "grep -oE '^[a-z]*/REQ-[0-9]{3,6}-'").replace(
        "--list 'origin/feat/REQ-*'", "--list 'origin/*'")
    assert widened != text
    rows = manifest_rows(widened, only, os.environ.copy())
    assert len(rows) == 1 and rows[0].startswith("innovate/REQ-123-x/r1/"), rows


@pytest.mark.skipif(shutil.which("grep") is None, reason="no grep")
def test_every_innovate_name_fails_the_manifest_filter():
    _, pattern, _ = manifest_filters(_read("manifest/SKILL.md"))
    names = _innovate_names()
    assert len(names) == 8 and all(n.startswith("innovate/") for n in names)
    proc = subprocess.run(["grep", "-E", pattern], input="\n".join(names) + "\n",
                          capture_output=True, text=True)
    assert proc.returncode == 1 and proc.stdout == "", proc.stdout
    # Benign: the REQ branch itself passes the same filter.
    proc = subprocess.run(["grep", "-E", pattern], input="feat/REQ-123-x\n",
                          capture_output=True, text=True)
    assert proc.stdout == "feat/REQ-123-x\n"


# --- the dogfood evidence (AC-1) -------------------------------------------------------

EVIDENCE_FILES = ("README.md", "requirement.md", "innovation-report.md", "scorecard.txt",
                  "run-outcome.jsonl", "state.json", "comparator.json")
_SHA = re.compile(r"^[0-9a-f]{40}$")


def _all_measured(evidence: Path) -> bool:
    """REQ-750 BR-10: a run whose criteria were all measured dispatched no comparator,
    so it has no comparator.json."""
    try:
        card = I._record(_evidence_state(evidence)).get("scorecard") or {}
    except Exception:  # noqa: BLE001 - an unreadable state is reported by the checks below
        return False
    criteria = card.get("criteria") or []
    return bool(criteria) and all(c.get("source") == "measured" for c in criteria)


def _evidence_state(evidence: Path) -> dict:
    data = json.loads((evidence / "state.json").read_text(encoding="utf-8"))
    return data if isinstance(data, dict) and "innovate" in data else {"innovate": data}


class _Recorded:
    """A citation checker that answers from the recorded scorecard: a token checks out
    for a stance when it is cited by one of that stance's checked values. The real
    checker is deterministic per (stance, token), so a recorded scorecard that is self
    consistent is rebuilt exactly by this one."""

    def __init__(self, scorecard: dict):
        self.ok = {}
        for stance, values in (scorecard.get("values") or {}).items():
            for value in values.values():
                if value.get("checked"):
                    self.ok.setdefault(stance, set()).update(value.get("citations") or [])

    def check(self, stance, token):
        return token in self.ok.get(stance, set())


def _replay_print(tmp: Path, data: dict, record: dict) -> subprocess.CompletedProcess:
    """`innovate.py scorecard --print` over the recorded state, in a scratch repo laid
    out as the primary checkout."""
    gate_branch = (record.get("gate") or {}).get("branch") or ""
    spec_dir = gate_branch.split("/")[1]
    state = tmp / "repo" / ".adlc" / "specs" / spec_dir / "pipeline-state.json"
    state.parent.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(tmp / "repo")], check=True)
    state.write_text(json.dumps(data), encoding="utf-8")
    return subprocess.run([sys.executable, str(INNOVATE_PY), "scorecard", "--state", str(state),
                           "--print"], capture_output=True, text=True, timeout=60)


def _recorded_measured(scorecard: dict) -> dict:
    """REQ-750: the measured orders a scorecard recorded, in ``measured_orders``' shape,
    so a replay rebuilds them as they were (code ranked them from the gate's record)."""
    values = scorecard.get("values") or {}
    out = {}
    for criterion in scorecard.get("criteria") or []:
        if criterion.get("source") != "measured":
            continue
        name = criterion["name"]
        cells = {s: (v.get(name) or {}) for s, v in values.items()}
        first = next(iter(cells.values()), {})
        out[name] = {"values": {s: c.get("value") for s, c in cells.items()},
                     "citations": list(first.get("citations") or []),
                     "order": (scorecard.get("order") or {}).get(name) or []}
    return out


def dogfood_problems(evidence: Path, tmp: Path) -> list[str]:
    problems = ["missing %s" % name for name in EVIDENCE_FILES if not (evidence / name).is_file()
                and not (name == "comparator.json" and _all_measured(evidence))]
    if problems:
        return problems
    readme = (evidence / "README.md").read_text(encoding="utf-8")
    if not re.search(r"\b20[0-9]{2}-[0-9]{2}-[0-9]{2}\b", readme):
        problems.append("README.md names no date")
    if not re.search(r"\b[0-9a-f]{7,40}\b", readme):
        problems.append("README.md names no commit")
    if not re.search(r"(?i)\b(claude code|codex|copilot|antigravity|gemini)\b", readme):
        problems.append("README.md names no harness")
    data = _evidence_state(evidence)
    record = I._record(data)
    gate = record.get("gate") or {}
    entries = record.get("entries") or {}
    # Three entries, three worktrees, three branches, all cut from one gate commit.
    if len(entries) != 3:
        problems.append("the run has %d entries, not 3" % len(entries))
    if not _SHA.match(gate.get("commit") or ""):
        problems.append("no gate commit is recorded")
    prefix = (gate.get("branch") or "").rsplit("/", 1)[0]
    if not (gate.get("branch") or "").endswith("/gate") or not prefix.startswith("innovate/"):
        problems.append("the gate branch is not innovate/<REQ>-<slug>/r<n>/gate")
    if len({e.get("worktree") for e in entries.values()}) != len(entries):
        problems.append("two entries share a worktree")
    for stance, entry in sorted(entries.items()):
        if entry.get("branch") != prefix + "/" + stance:
            problems.append("%s is not on %s/%s" % (stance, prefix, stance))
        if entry.get("worktree") in (None, gate.get("worktree")):
            problems.append("%s has no worktree of its own" % stance)
        if entry.get("head") == gate.get("commit"):
            problems.append("%s has no commit past the gate" % stance)
    scorecard = record.get("scorecard")
    if not isinstance(scorecard, dict):
        return problems + ["the run did not reach the scorecard"]
    criteria = scorecard.get("criteria") or []
    survivors = list(scorecard.get("totals") or {})
    # Every value of every survivor carries its citations, checked or unverified, and a
    # checked value cites at least one thing.
    for stance in survivors:
        for criterion in criteria:
            value = ((scorecard.get("values") or {}).get(stance) or {}).get(criterion["name"])
            if not isinstance(value, dict) or not isinstance(value.get("checked"), bool):
                problems.append("%s on %s has no checked flag" % (stance, criterion["name"]))
            elif value["checked"] and not value.get("citations") and criterion.get("source") != "measured":
                # REQ-750: a measured test: criterion's value is the gate's own record and
                # cites nothing; every other checked value cites at least one thing.
                problems.append("%s on %s is checked with no citation" % (stance, criterion["name"]))
    # Replay: the recorded comparator reply, through the code's own reply check, order,
    # totals and recommendation, rebuilds the recorded scorecard.
    measured = _recorded_measured(scorecard)
    if (evidence / "comparator.json").is_file():
        reply_value = json.loads((evidence / "comparator.json").read_text(encoding="utf-8"))
    else:
        reply_value = {"values": [], "order": []}
    reply, problem = I.check_score_reply(reply_value, [c["name"] for c in criteria], measured=list(measured))
    if reply is None:
        return problems + ["comparator.json: " + problem]
    rebuilt = I.build_scorecard(criteria, survivors, reply, _Recorded(scorecard), measured)
    for key in ("values", "order", "totals", "recommendation", "tie"):
        if rebuilt.get(key) != scorecard.get(key):
            problems.append("the replayed scorecard's %s differs from the recorded one" % key)
    # The print: every survivor's value on every criterion shown checked or unverified,
    # and the same criterion rows the run printed.
    proc = _replay_print(tmp, data, record)
    if proc.returncode != 0:
        return problems + ["scorecard --print exited %d: %s" % (proc.returncode, proc.stderr.strip())]
    shown = scorecard_print_problems(proc.stdout, criteria, survivors)
    problems += shown
    printed = (evidence / "scorecard.txt").read_text(encoding="utf-8").splitlines()
    for line in proc.stdout.splitlines():
        if any(line.startswith("| %s (weight" % c["name"]) for c in criteria) and line not in printed:
            problems.append("scorecard.txt lacks the row %r" % line[:80])
        # BR-9: each criterion's order line is the one the run printed, apart from the
        # source mark REQ-750 adds (a criterion recorded with no source reads
        # "not recorded"; none is inferred).
        if line.startswith("criterion "):
            criterion = next((c for c in criteria if line.startswith("criterion %s (weight" % c["name"])), None)
            mark = ", %s)" % (criterion.get("source") or "not recorded") if criterion else None
            if criterion and criterion.get("source") is None and line.replace(mark, ")", 1) not in printed:
                problems.append("scorecard.txt lacks the order line %r" % line[:80])
    # The run-outcome line carries the innovate object with the run's stances.
    lines = [json.loads(ln) for ln in
             (evidence / "run-outcome.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines or not isinstance(lines[-1].get("innovate"), dict):
        problems.append("run-outcome.jsonl carries no innovate object")
    # AC-9: the recorded run renders through today's report code with no error, and
    # each criterion recorded with no source is marked not recorded (BR-9).
    try:
        rendered = I.render_report(record, "REQ-001", None)
    except Exception as exc:  # noqa: BLE001 - any failure to render is the finding
        problems.append("render_report raised %s on the recorded run" % type(exc).__name__)
        rendered = ""
    for criterion in criteria:
        want = "- `%s` (weight %d): %s" % (criterion["name"], criterion["weight"],
                                          criterion.get("source") or "not recorded")
        if rendered and want not in rendered:
            problems.append("the rendered report does not mark %s %s" % (
                criterion["name"], criterion.get("source") or "not recorded"))
    report = (evidence / "innovation-report.md").read_text(encoding="utf-8")
    for stance, entry in sorted(entries.items()):
        if entry.get("branch") and entry["branch"] not in report:
            problems.append("innovation-report.md does not name %s" % entry["branch"])
    return problems


def scorecard_print_problems(stdout: str, criteria: list, survivors: list) -> list[str]:
    problems = []
    rows = stdout.splitlines()
    header = "| | %s |" % " | ".join(survivors)
    if header not in rows:
        problems.append("the printed table has no column per survivor")
    for criterion in criteria:
        row = [ln for ln in rows if ln.startswith("| %s (weight %d) |" % (criterion["name"],
                                                                         criterion["weight"]))]
        if len(row) != 1:
            problems.append("no printed row for %s" % criterion["name"])
            continue
        cells = row[0].strip("|").split(" | ")[1:]
        marked = [c for c in cells if re.search(r"\((checked|unverified|measured), rank [0-9]+\)\s*$", c)]
        if len(cells) != len(survivors) or len(marked) != len(survivors):
            problems.append("a value on %s is shown neither checked, unverified nor measured" % criterion["name"])
    return problems


def test_scorecard_print_check_fires():
    """The print check itself: a row whose cell carries no mark is a finding."""
    criteria, survivors = [{"name": "speed", "weight": 2}], ["minimal", "ideal"]
    good = ("| | minimal | ideal |\n|---|---|---|\n"
            "| speed (weight 2) | 4 ms (checked, rank 1) | 9 ms (unverified, rank 2) |\n")
    assert scorecard_print_problems(good, criteria, survivors) == []
    bad = good.replace(" (unverified, rank 2)", "")
    assert scorecard_print_problems(bad, criteria, survivors) == [
        "a value on speed is shown neither checked, unverified nor measured"]
    # REQ-750: a measured benchmark cell is marked too.
    measured = good.replace("(checked, rank 1)", "(measured, rank 1)").replace("(unverified, rank 2)",
                                                                             "(measured, rank 2)")
    assert scorecard_print_problems(measured, criteria, survivors) == []


@pytest.mark.skipif(not DOGFOOD.is_dir(),
                    reason="dogfood-innovate/ is absent: the AC-1 run needs live models in an "
                           "interactive session (BR-7) and has not been recorded on this tree")
@pytest.mark.skipif(not HAS_GIT, reason="git not installed")
def test_dogfood_evidence_scorecard_is_cited(tmp_path):
    assert dogfood_problems(DOGFOOD, tmp_path) == []


def test_replay_rebuilds_a_scorecard_with_measured_criteria():
    """REQ-750: a scorecard recorded after REQ-750 (criteria with a source, measured
    orders built by code) is rebuilt exactly from what it recorded, with no
    comparator reply when no criterion is judged (LESSON-963: the writer's own
    shape)."""
    criteria = [{"name": "speed", "weight": 2, "kind": "benchmark", "source": "measured",
                 "benchmark": "b", "direction": "lower-is-better"},
                {"name": "correct", "weight": 3, "kind": "test", "source": "measured"}]
    entries = {s: {"gateResults": {"acceptance": {"passed": 2, "total": 2, "failed": []},
                                   "benchmarks": {"b": v}}} for s, v in (("x", 3), ("y", 1.5))}
    measured = I.measured_orders(criteria, ["x", "y"], entries)
    reply, problem = I.check_score_reply({"values": [], "order": []}, ["speed", "correct"],
                                         measured=list(measured))
    assert problem is None
    card = I.build_scorecard(criteria, ["x", "y"], reply, _Recorded({}), measured)
    replayed = _recorded_measured(card)
    assert replayed == measured
    rebuilt = I.build_scorecard(card["criteria"], ["x", "y"], reply, _Recorded(card), replayed)
    for key in ("criteria", "values", "order", "totals", "recommendation"):
        assert rebuilt[key] == card[key], key


@pytest.mark.skipif(not DOGFOOD.is_dir(), reason="dogfood-innovate/ is absent")
def test_all_measured_reads_the_recorded_sources(tmp_path):
    """REQ-750 BR-10: comparator.json may be absent only when every recorded criterion is
    measured. A mixed or source-less scorecard still needs it."""
    def evidence(criteria):
        directory = tmp_path / str(len(list(tmp_path.iterdir())))
        directory.mkdir()
        # The recorded run's own record, so the state has the writer's shape (LESSON-963).
        data = _evidence_state(DOGFOOD)
        data["innovate"]["scorecard"]["criteria"] = criteria
        (directory / "state.json").write_text(json.dumps(data), encoding="utf-8")
        return directory
    measured = {"name": "speed", "weight": 2, "source": "measured"}
    judged = {"name": "clarity", "weight": 1, "source": "judged"}
    assert _all_measured(evidence([measured])) is True
    assert _all_measured(evidence([measured, judged])) is False
    assert _all_measured(evidence([{"name": "speed", "weight": 2}])) is False
    assert _all_measured(evidence([])) is False
    missing = [p for p in dogfood_problems(evidence([measured]), tmp_path / "x") if "comparator.json" in p]
    assert missing == []
    missing = [p for p in dogfood_problems(evidence([measured, judged]), tmp_path / "y") if "comparator.json" in p]
    assert missing == ["missing comparator.json"]
