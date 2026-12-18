#!/usr/bin/env python3
"""run_outcome.py — the deterministic RunOutcome emitter and its state writers (REQ-648).

One JSON line per pipeline terminal, derived by code from the primary-path
``pipeline-state.json`` rather than from the model's recollection (LESSON-012).
The model supplies only what exists nowhere else: the terminal tag, the engine,
a halt reason, and the consolidated Phase-5 findings (they live in the
conversation). Every count, class, retry total, the elapsed time, the toolkit
stamp and the redaction are computed here.

Subcommands::

    emit --state S --terminal T --engine E [--reason R] [--req REQ-xxx]
        Print one JSON line (every value a string; counts are quoted decimals
        or "-"). ``emit-run-outcome.sh`` appends it to the log.
        ``--terminal rejected`` is a usage error with any engine but ``exec``,
        and its line has an empty ``blocked_reason`` (REQ-719 BR-18). The
        nested values are four optional objects, last: ``innovate``, present
        only when the state has an ``innovate`` key (REQ-741 BR-21), then
        ``adversary``, present only when the state has a ``specAttack`` record
        (REQ-740 BR-11), then
        ``crossFamily``, present only when the state recorded a cross-family
        review (REQ-722 BR-13), then ``arbiter``, present only when the state
        has an ``arbiter`` record (REQ-723 BR-14). A line for a state written
        before any of them is unchanged. Before those four, two derived objects
        (REQ-742): ``phaseSeconds``, the wall-clock seconds of each completed
        phase, derived from ``startedAt`` and ``phaseHistory`` (read from the
        worktree copy named in ``repos`` when this copy has no history, so an
        early terminal carries them too), and ``phaseAgents``, the agent count
        and token total per phase from ``agentUsage``. Each is present only when
        non-empty; a timestamp that cannot be used drops one contribution with
        one ``run-outcome:`` stderr line, and never fails the emit. Right after
        ``phaseAgents``, ``panelSkips`` (REQ-745 BR-8): the skips per routable
        reviewer recorded in ``verify.panel``, summed over repos, present only
        when ``verify.panel`` is a non-empty list.
    record-harness --state S --toolkit-root DIR [--fresh]
        Write ``harness: {version, sha}`` once; on a resume an existing one is
        kept (BR-10, never re-read). ``--fresh`` — a fresh Step 0, decided from
        the progress record exactly as ``adlc_lessons --fresh`` is (LESSON-719),
        never from whether the key exists — re-stamps it and clears the
        ``validateAttempts``, ``verify``, ``lessonsWritten``,
        ``crossFamilyReview``, ``arbiter``, ``specAttack`` and ``agentUsage`` an
        earlier run of the same REQ left in the primary-path copy.
    record-validate --state S --phase 1|3 --attempt N
        Set ``validateAttempts.phase<N>`` to max(existing, N): absolute and
        monotone, so a replay or a repeated call never double-counts.
    record-verify --state S --findings FILE|- [--loops N]
        Normalise the findings (severity scale, BR-6 class tiers, ``fixed``,
        an integer ``line``, REQ-722's ``source``, ``disposition``,
        ``declineReason`` and a true ``mustFix``, and REQ-723's ``verdict``) and
        replace ``verify.findings``; stamp ``consolidatedAt``. A finding that
        omits ``disposition`` or ``declineReason`` takes them from the earlier
        entry with the same dedupe key, its ``source`` is the union of both,
        and a ``mustFix: true`` is kept, so a later re-record cannot erase a
        decline or make a must-fix finding deferrable (REQ-722 BR-8). The
        arbiter's ``verdict`` (REQ-723 BR-11) is kept the same way: one the
        input omits comes from the earlier entry, else from the latest
        ``arbiter.passes[].verdicts`` item with the same dedupe key (the
        workflow engine records ``verify`` after the arbiter). An existing
        ``verify.panel`` (REQ-745, written by ``panel_route.py``) is kept.
    record-cross-family --state S --repo ID --status ran|skipped [--reason R]
                        --implementer F --reviewer F [--findings N] [--dropped N]
        Write ``crossFamilyReview.<repo>`` at the moment the review runs or
        skips (REQ-722 BR-5). ``--reason`` is required exactly when skipped
        and must be one of ``cross_family.SKIP_REASONS``; both families must be
        members of the ``model_family`` enum. Every value is a constrained id
        or a count, validated and never redacted (LESSON-744).
    record-lessons-written --state S (--ids LESSON-a,LESSON-b | --no-entry)
        Record ``/wrapup``'s ``### Lessons captured`` outcome.
    record-phase --state S (--phase N --name NAME | --start)
        Append one ``phaseHistory`` completion entry ``{phase, name,
        completedAt}``, stamped by this code (REQ-742 BR-9): the writer for an
        engine that has no Gate Protocol of its own (the workflow engine).
        ``--start`` instead sets ``startedAt`` to now when the state has none, and
        keeps one that is there (a resume): the start of Phase 0's interval.
        ``--start --fresh`` is a fresh run's: it sets ``startedAt`` to now and clears
        the ``phaseHistory`` and ``agentUsage`` an earlier run of the REQ left behind
        (BR-10), for an engine whose fresh run reuses the state file.
    record-agent-usage --state S --entries FILE|- [--replace AGENT]
        Append ``agentUsage`` entries, each ``{phase, agent, tokens}`` in the
        input and stamped ``at`` here (REQ-742 BR-4). Any invalid entry refuses
        the whole input (exit 2, nothing written). ``--replace AGENT`` first
        removes every entry with that agent name, so a writer that re-reads a
        whole session transcript at each terminal never doubles it.
    record-carry --state S --from W
        Copy every top-level key of W (the worktree copy) that S (the
        primary-path copy) lacks into S, before teardown deletes W. S's own keys
        win, so the records above, ``lessons`` and the terminal record survive.

Exit codes: 0 ok; 1 a state file that cannot be read or written; 2 usage.
Every state write is atomic (tempfile in the same directory + ``os.replace``)
and merge-preserving: it reads the file, sets one key, and writes the rest back
unchanged — the ``tools/adlc/lessons.py`` ``write_state`` pattern.

Stdlib only: the plugin route runs it with the system ``python3``.
"""
import argparse
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile

# --- vocabularies ------------------------------------------------------------

TERMINALS = ("merged", "pr-ready", "blocked", "failed", "rejected")
ENGINES = ("solo", "legacy", "workflow", "exec")
# `rejected` is a person declining a PR at the exec engine's merge gate
# (REQ-719 BR-18). Only that engine has the gate, so only it may write this
# terminal: the check names the one engine allowed, and any engine added later
# starts refused.
REJECTED_ENGINE = "exec"
# `arbiter-dispute` is the solo run's fifth halt: the fixer disputes an `upheld`
# verdict and asks the operator (REQ-723 BR-7, ADR-6). `arbiter-verdicts` is the
# workflow engine's Phase-6 hold when `arbiter.py check` refuses (REQ-723 BR-13).
# `adversary-questions` is halt #2 raised in Phase 1 by the spec attack's open
# questions, counted apart from the reflector's (REQ-740 BR-5, ADR-8).
# `adversary-findings` is the workflow engine's hold when the spec-attack record
# does not bind: a step that could not complete, or `spec_attack.py check` refusing
# at Phase 6 (REQ-740, TASK-365).
# `panel-route` is the workflow engine's hold for the panel route (REQ-745 BR-10, ADR-6): at
# Phase 6 when `panel_route.py check` refuses the final diff, and at Phase 5 when a reviewer
# re-routed after the last fix pass raises a blocking finding (detail lines `late: …`).
BLOCKED_REASONS = (
    "validation-exhausted", "reflector-questions", "merge-conflict",
    "merge-unverified", "close-out-failed", "setup-error", "no-worktree",
    "no-pr", "aborted", "cross-family-dispositions", "arbiter-dispute", "arbiter-verdicts",
    "adversary-questions", "adversary-findings", "panel-route", "other",
)
# Reasons only the exec engine writes: its `abort` verb ended the run (REQ-719 BR-19).
EXEC_ONLY_REASONS = ("aborted",)
SEVERITIES = ("Critical", "Major", "Minor", "Nit")
# Agents that use a High/Medium/Low scale map on emission (REQ-648 Entities).
SEVERITY_MAP = {
    "critical": "Critical", "major": "Major", "minor": "Minor", "nit": "Nit",
    "high": "Major", "medium": "Minor", "low": "Nit", "info": "Nit",
}

# The documented key list, in emission order. The structural test pins it.
# `innovate` (REQ-741 BR-21), `adversary` (REQ-740 BR-11), `crossFamily` (REQ-722
# BR-13) and then `arbiter` (REQ-723 BR-14) are last, so a reader that finds a flat
# key by its first occurrence never reads a nested one, and each is optional: emitted
# only when the state holds something for it (OPTIONAL_KEYS). `innovate` and then
# `adversary` go first among them and neither has a `status` key (REQ-741 ADR-10,
# REQ-740 ADR-5): check-run-outcomes.sh reads the first `"adversary":{`, reads
# `arbiter` as the last `"arbiter":{` with no `{` after it and the cross-family block
# by scanning `"status":"` to the end of the line, and an object after either would
# break both. REQ-742's `phaseSeconds` and `phaseAgents`, then REQ-745's `panelSkips`,
# come before all four (below).
KEYS = (
    "timestamp", "skill", "step", "req", "repo", "engine", "toolkit_version",
    "toolkit_sha", "terminal", "blocked_reason", "validate_retries",
    "verify_loops", "findings_critical", "findings_major", "findings_minor",
    "findings_nit", "finding_classes", "lessons_cited", "lessons_written",
    "elapsed_s", "phaseSeconds", "phaseAgents", "panelSkips", "innovate", "adversary", "crossFamily",
    "arbiter",
)
# `phaseSeconds` and `phaseAgents` (REQ-742) go first among the optional objects, before
# `innovate`: the readers find a flat key by its first occurrence, the arbiter object as
# the last `"arbiter":{`, and the cross-family block by scanning `"status":"` to the end
# of the line, so an object placed before all of them, with no `status` key and no inner
# key a flat reader or the innovate object names, changes nothing any of them reads
# (REQ-742 BR-11, ADR-1). REQ-745's `panelSkips` follows `phaseAgents` by the same rule:
# its keys are the four routable reviewers' names, none of which a reader names, and it
# has no `status` key.
OPTIONAL_KEYS = ("phaseSeconds", "phaseAgents", "panelSkips", "innovate", "adversary", "crossFamily",
                 "arbiter")
#: The panel members REQ-745's router may skip, in panel order: `panelSkips`' keys, in
#: emission order (the reflector and correctness-reviewer always run).
ROUTABLE_AGENTS = ("quality-reviewer", "architecture-reviewer", "test-auditor", "security-auditor")
#: The phases a `phaseHistory` completion entry or an `agentUsage` entry may name.
PHASES = tuple(range(9))
#: An `agentUsage` agent name: a constrained id, validated, never redacted (LESSON-744).
AGENT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}\Z")
#: What a `record-phase` name is cut to.
PHASE_NAME_CUT_RE = re.compile(r"[^A-Za-z0-9 ._()-]")
PHASE_NAME_MAX = 64
# The counts inside `crossFamily`, in emission order, before its `repos` map.
CROSS_FAMILY_COUNTS = ("findings", "cross_only", "fixed", "declined")
# The keys of the `arbiter` object, in emission order: `passes` (the passes with an
# outcome, ran or skipped), the verdict counts summed over every pass that ran
# (ARBITER_COUNTS, read from `arbiter.passes[].counts`), `skipped`, and the classes
# of the findings whose final verdict refuted or downgraded them (BR-14, per class).
ARBITER_COUNTS = ("upheld", "downgraded", "refuted", "cannotDecide", "rejected")
ARBITER_KEYS = ("passes",) + ARBITER_COUNTS + ("skipped", "refutedClasses", "downgradedClasses")
# A verdict's `at`: the `_iso_now()` stamp arbiter.py writes.
ISO_Z_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z")
COUNT_KEYS = (
    "validate_retries", "verify_loops", "findings_critical", "findings_major",
    "findings_minor", "findings_nit",
)

# A finding's class (BR-6): a reviewer-emitted pattern name, a lesson id, or a
# title slug. The format admits no credential shape, which is why the class is
# exempt from free-text redaction.
REVIEWER_CLASS_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+){0,5}\Z")
LESSON_ID_RE = re.compile(r"^LESSON-[0-9]{3,6}\Z")
TITLE_SLUG_RE = re.compile(r"^title-slug:[a-z0-9-]+\Z")
CLASS_RE = re.compile(
    r"^([a-z0-9]+(-[a-z0-9]+){0,5}|LESSON-[0-9]{3,6}|title-slug:[a-z0-9-]+)\Z")
REQ_ID_RE = re.compile(r"^REQ-[0-9]{3,6}\Z")
VERSION_RE = re.compile(r"^[0-9A-Za-z._+-]{1,64}\Z")
SHA_RE = re.compile(r"^[0-9a-f]{4,40}\Z")
# A `crossFamilyReview` key: a repo id as `pipeline-state.json` `repos` names it
# (exec_safety.VALID_REPO_ID's charset). No `"` or `\`, so the run-outcome
# line's awk reader can find it.
REPO_ID_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,63}\Z")  # the cross-family repo-id charset
# The member a finding's `source` names for the six-agent panel (REQ-722 BR-7);
# the other member is cross_family.SOURCE.
PANEL_SOURCE = "panel"

# The whitespace a JavaScript `\s` and `String.prototype.trim` match, so
# dedupe_key() normalises a title exactly as the workflow engine's dedupeKey().
_JS_SPACE = ("\t\n\v\f\r   " + "".join(chr(c) for c in range(0x2000, 0x200b))
             + "    　﻿")
_JS_SPACE_RUN = re.compile("[" + re.escape(_JS_SPACE) + "]+")


def _load_credential_redact():
    """tools/adlc/credential_redact.py, the toolkit's one Python copy of the
    credential chains (REQ-671 ADR-3), loaded by path from this file's own
    toolkit so nothing is added to ``sys.path``."""
    here = os.path.dirname(os.path.realpath(__file__))
    path = os.path.join(os.path.dirname(os.path.dirname(here)), "tools", "adlc", "credential_redact.py")
    spec = importlib.util.spec_from_file_location("adlc_credential_redact", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The five-arm chain: credential_redact.INTAKE_PATTERN, the same chain as
# tools/delegate/emit-telemetry.sh's sed line (REQ-415). REQ-671 landed first,
# so this module uses its copy instead of keeping a second one (LESSON-441);
# test_run_outcome.py still runs the real sed line against it.
_CREDENTIALS = _load_credential_redact()
REDACT_RE = _CREDENTIALS.INTAKE_PATTERN
REDACTED = _CREDENTIALS.REPLACEMENT


class RunOutcomeError(Exception):
    """A state file that cannot be read or written (rc 1)."""


_SIBLINGS = {}


def _sibling(name):
    """``tools/delegate/<name>.py``, loaded by path on first use and cached.

    ``cross_family`` holds the REQ-722 vocabularies (``SKIP_REASONS``,
    ``REVIEW_STATUSES``, ``DISPOSITIONS``, ``SOURCE``), ``model_family`` the
    one ``ModelFamily`` enum, ``arbiter`` the REQ-723 ones (``VERDICTS``,
    ``SKIP_REASONS``, ``PASSES``), ``spec_attack`` the REQ-740 ``adversary``
    object (``summary``) and ``innovate`` the REQ-741 ``innovate`` object
    (``summary``): each is read from its owner, never copied.
    Loaded lazily, so a state written before REQ-722 never needs any of them,
    and its line is built exactly as before.
    """
    # One of the by-path loaders, kept alike: cross_family._load_sibling,
    # _machine_config._model_family, arbiter._sibling, spec_attack._sibling,
    # innovate._sibling, innovate_gate._sibling and
    # tools/adlc/harness_adapter.py's model_families. A fix to how one loads (or
    # fails to) belongs in all eight.
    if name not in _SIBLINGS:
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), name + ".py")
        try:
            spec = importlib.util.spec_from_file_location("adlc_delegate_" + name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except (OSError, ImportError, SyntaxError) as exc:
            raise RunOutcomeError(f"cannot load {path}: {exc}") from exc
        _SIBLINGS[name] = module
    return _SIBLINGS[name]


class UsageError(Exception):
    """A bad argument (rc 2)."""


# --- pure helpers ------------------------------------------------------------

def redact(text):
    """Replace every credential-shaped run with ``[REDACTED]``."""
    return REDACT_RE.sub(REDACTED, text if isinstance(text, str) else str(text))


def redact_reason(text, checker=None):
    """A ``declineReason`` redacted, its verified citations kept whole (REQ-722 BR-8).

    ``cross_family.py check-decline`` qualified the reason by its citations and checks
    it again at Phase 6 from what this writes, so a real citation the chain would cut
    into (``tools/risk-assessment-<20 more>.py:12`` holds an ``sk-`` run) must survive.
    A chain match is left alone only when it lies wholly inside a span ``checker``
    (a ``cross_family.DeclineChecker`` over the run's worktree) confirms against
    ``HEAD``: a tracked file with the line in range, or a test the tracked test file
    defines. A credential merely shaped like a citation names nothing the repository
    holds, so it is redacted (Phase-5 Step D security fix). With no ``checker`` (no
    worktree to check against) every match is redacted, as :func:`redact` would.
    """
    text = text if isinstance(text, str) else str(text)
    kept = checker.confirmed_spans(text) if checker is not None else []
    out = []
    at = 0
    for match in REDACT_RE.finditer(text):
        if any(start <= match.start() and match.end() <= end for start, end in kept):
            continue
        out += [text[at:match.start()], REDACTED]
        at = match.end()
    out.append(text[at:])
    return "".join(out)


def decline_checker(state_path):
    """A ``cross_family.DeclineChecker`` over the primary repo's worktree named in the
    state file, or ``None`` when the state names none, or none that is a checkout.
    Only :func:`redact_reason` uses it, and ``None`` there means plain redaction."""
    try:
        with open(state_path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    repos = data.get("repos") if isinstance(data, dict) else None
    if not isinstance(repos, dict):
        return None
    for entry in repos.values():
        if isinstance(entry, dict) and entry.get("primary") is True:
            worktree = entry.get("worktree")
            if isinstance(worktree, str) and os.path.isdir(os.path.join(worktree, ".git")) \
                    or isinstance(worktree, str) and os.path.isfile(os.path.join(worktree, ".git")):
                return _sibling("cross_family").DeclineChecker(worktree)
    return None


def as_int(value):
    """``value`` as a non-negative int, or None. Booleans are not counts."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def normalize_severity(value):
    """Map any agent's severity onto Critical|Major|Minor|Nit; unknown → Minor."""
    if isinstance(value, str):
        mapped = SEVERITY_MAP.get(value.strip().lower())
        if mapped:
            return mapped
    return "Minor"


def title_slug(title):
    """``title-slug:<slug>`` of a free-form title: at most six lowercase words."""
    words = re.findall(r"[a-z0-9]+", (title or "").lower())[:6]
    return "title-slug:" + ("-".join(words) if words else "untitled")


def finding_class(finding):
    """BR-6 class, in tier order: the matched lesson id, the reviewer-emitted
    class, then a slug of the title. Every result matches ``CLASS_RE``."""
    lesson = finding.get("lessonId")
    if isinstance(lesson, str) and LESSON_ID_RE.match(lesson):
        return lesson
    cls = finding.get("class")
    if isinstance(cls, str):
        if REVIEWER_CLASS_RE.match(cls) or LESSON_ID_RE.match(cls) or TITLE_SLUG_RE.match(cls):
            return cls
    return title_slug(finding.get("title"))


def class_tier(cls):
    """``lesson`` | ``title-slug`` | ``reviewer`` — the Recurrence row label."""
    if LESSON_ID_RE.match(cls):
        return "lesson"
    if cls.startswith("title-slug:"):
        return "title-slug"
    return "reviewer"


def normalize_blocked_reason(reason):
    """Map a halt reason — a solo token or the workflow's free text — onto the
    closed ``blocked_reason`` enum (BR-5). Empty stays empty."""
    text = (reason or "").strip().lower()
    if not text:
        return ""
    if text in BLOCKED_REASONS:
        return text
    # `spec-revalidation` is the workflow engine's second Phase-1 gate (BUG-336).
    if text.endswith(("-validation", "-revalidation")) or text.startswith("validation"):
        return "validation-exhausted"
    if text.startswith("reflector"):
        return "reflector-questions"
    if text in ("needs-manual-rebase", "trial-merge") or text.startswith("merge-conflict") \
            or text.startswith("merge conflict"):
        return "merge-conflict"
    if text.startswith("merge-unverified") or "could not be verified" in text:
        return "merge-unverified"
    if text in ("phase0-no-worktree", "no-worktree"):
        return "no-worktree"
    if text in ("phase8-no-pr", "no-pr"):
        return "no-pr"
    if text in ("phase8-no-repo", "setup-error") or text.startswith("setup"):
        return "setup-error"
    if text.startswith("close-out"):
        return "close-out-failed"
    if text.startswith("arbiter-dispute") or text.startswith("arbiter dispute"):
        return "arbiter-dispute"
    if text.startswith("arbiter-verdicts") or text.startswith("arbiter verdicts"):
        return "arbiter-verdicts"
    if text.startswith("adversary-questions") or text.startswith("adversary questions"):
        return "adversary-questions"
    if text.startswith("adversary-findings") or text.startswith("adversary findings"):
        return "adversary-findings"
    if text.startswith("panel-route") or text.startswith("panel route"):
        return "panel-route"
    return "other"


def validate_retries(attempts):
    """Σ max(attempts − 1, 0) over phase1 and phase3; a phase that never ran,
    or a value that is not a count, contributes 0."""
    if not isinstance(attempts, dict):
        return 0
    total = 0
    for key in ("phase1", "phase3"):
        n = as_int(attempts.get(key))
        if n:
            total += max(n - 1, 0)
    return total


def _iso_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc)
    except ValueError:
        pass
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)


def _primary_repo(state):
    repos = state.get("repos")
    if not isinstance(repos, dict) or not repos:
        return None
    for rec in repos.values():
        if isinstance(rec, dict) and rec.get("primary") is True:
            return rec
    first = next(iter(repos.values()))
    return first if isinstance(first, dict) else None


def _repo_name(state):
    rec = _primary_repo(state) or {}
    path = rec.get("path") if isinstance(rec.get("path"), str) else ""
    if not path:
        return "-"
    path = re.sub(r"/\.worktrees/.*$", "", path.rstrip("/"))
    return os.path.basename(path) or "-"


def _ids(values):
    if isinstance(values, str):
        values = values.split(",")
    if not isinstance(values, list):
        return []
    out = []
    for v in values:
        v = v.strip() if isinstance(v, str) else ""
        if LESSON_ID_RE.match(v) and v not in out:
            out.append(v)
    return out


def consolidation_recorded(state):
    """True when R3 has recorded a Phase-5 consolidation: ``verify`` holds a
    ``consolidatedAt`` stamp. An empty findings list then means the panel found
    nothing; no ``verify`` at all means nobody recorded what it found (REQ-723)."""
    verify = state.get("verify")
    return isinstance(verify, dict) and isinstance(verify.get("consolidatedAt"), str)


def finding_repo(finding):
    """A finding's ``repo`` when it is a repo id, else None (cross-repo mode, REQ-723 BR-5)."""
    repo = finding.get("repo") if isinstance(finding, dict) else None
    return repo if isinstance(repo, str) and REPO_ID_RE.match(repo) else None


def _findings(state):
    verify = state.get("verify")
    if not isinstance(verify, dict):
        return []
    found = verify.get("findings")
    return [f for f in found if isinstance(f, dict)] if isinstance(found, list) else []


# --- REQ-722: cross-family findings and the review record ---------------------

def dedupe_key(finding):
    """A finding's identity across re-records: its file plus its title lowercased,
    with each whitespace run collapsed to one space and the ends trimmed. The
    workflow engine's ``dedupeKey()`` and Step B's merge use the same key."""
    path = finding.get("file") if isinstance(finding.get("file"), str) else ""
    title = finding.get("title") if isinstance(finding.get("title"), str) else ""
    return (path, _JS_SPACE_RUN.sub(" ", title.lower()).strip(_JS_SPACE))


def finding_sources(value):
    """``source`` as a sorted, de-duplicated list of the closed members, or None.

    A lone string counts as a one-item list, so a cross-family finding cannot
    lose its identity by its shape. Unknown members are dropped, and a value
    with no known member is no ``source`` at all (absent stays absent).
    """
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return None
    allowed = (PANEL_SOURCE, _sibling("cross_family").SOURCE)
    kept = sorted({v for v in value if isinstance(v, str) and v in allowed})
    return kept or None


def finding_extras(finding, checker=None, with_verdict=True):
    """The REQ-722 and REQ-723 fields of one finding, each kept only when valid:
    ``source`` (closed members), ``disposition`` (``cross_family.DISPOSITIONS``),
    ``declineReason`` (free text, so redacted, its citations kept:
    :func:`redact_reason`), ``mustFix`` when it is ``true``, which
    ``check-dispositions`` reads (a must-fix finding is never ``deferred``), on
    any finding, ``repo`` when it is a repo id (:func:`finding_repo`), and the
    arbiter's ``verdict`` (:func:`finding_verdict`). A
    finding with none of these — every finding written before REQ-722 — gets
    none, and loads nothing.

    ``with_verdict=False`` is the R3 input's reading: a verdict there is never
    taken, because only ``arbiter.py record`` writes one (REQ-723 BR-7, BR-11). A
    verdict in the input would otherwise replace the arbiter's and decline an
    upheld Critical; the earlier entry and the arbiter's record supply it instead."""
    extras = {}
    if any(k in finding for k in ("source", "disposition", "declineReason")):
        sources = finding_sources(finding.get("source"))
        if sources:
            extras["source"] = sources
        if finding.get("disposition") in _sibling("cross_family").DISPOSITIONS:
            extras["disposition"] = finding["disposition"]
        reason = finding.get("declineReason")
        if isinstance(reason, str) and reason.strip():
            extras["declineReason"] = redact_reason(reason, checker)
    # mustFix and verdict stand alone too: a writer that passes either without a
    # REQ-722 key never loses it (check-dispositions and arbiter.py check read them).
    if finding.get("mustFix") is True:
        extras["mustFix"] = True
    repo = finding_repo(finding)
    if repo is not None:
        extras["repo"] = repo
    if with_verdict and "verdict" in finding:
        verdict = finding_verdict(finding["verdict"], checker)
        if verdict is not None:
            extras["verdict"] = verdict
    return extras


# --- REQ-723: the arbiter's verdicts and its pass record -----------------------

def evidence_ok(entry, checker=None):
    """True when a verdict's evidence entry may be stored as it is.

    An entry is a constrained token, kept verbatim or dropped, never edited
    (LESSON-744): exactly one citation by ``cross_family``'s grammar
    (``path:line``, ``path:start-end`` or ``test:<path>::<name>``), no ``..``,
    its path under the BR-6 rule. The grammar alone is no reason to skip
    redaction (LESSON-916): an entry the credential chain matches is kept only
    when every match lies inside a citation ``checker`` confirms at ``HEAD``,
    exactly :func:`redact_reason`'s rule, so with no ``checker`` it is dropped.
    """
    if not isinstance(entry, str) or not entry or ".." in entry:
        return False
    cf = _sibling("cross_family")
    cite = cf._PATH_CITE_RE.fullmatch(entry) or cf._TEST_CITE_RE.fullmatch(entry)
    if cite is None or not cf.path_ok(cite.group(1)):
        return False
    return REDACT_RE.search(entry) is None or redact_reason(entry, checker) == entry


def _arbiter_family(value):
    try:
        return _sibling("model_family").parse_family(value)
    except ValueError:
        return _sibling("model_family").UNKNOWN


def finding_verdict(value, checker=None):
    """A ``verify`` entry's ``verdict`` re-validated, or None when it is not one.

    The state file is data (LESSON-008); the R3 input never supplies one. ``verdict`` (a final
    one: ``cannot-decide`` is recorded ``upheld``), ``severity`` and ``pass`` are
    what a verdict is, so any of them outside its vocabulary drops the whole
    verdict. The rest is kept field by field: ``evidence`` entries by
    :func:`evidence_ok`, of the first ``arbiter.MAX_EVIDENCE``; ``reason`` and
    ``rejected`` are free text, redacted as ``declineReason`` is;
    ``arbiterFamily`` a ``ModelFamily`` member, else ``unknown``; ``at`` the
    ISO-8601 Z stamp; ``proposed`` one of ``arbiter.VERDICTS``; ``missing`` only
    when ``true``. The key order is the one ``arbiter.py record`` writes.
    """
    if not isinstance(value, dict):
        return None
    vocab = _sibling("arbiter")
    final = tuple(v for v in vocab.VERDICTS if v in vocab.COUNT_KEYS)
    kind, severity, n = value.get("verdict"), value.get("severity"), value.get("pass")
    if kind not in final or severity not in SEVERITIES or type(n) is not int or n not in vocab.PASSES:
        return None
    evidence = value.get("evidence") if isinstance(value.get("evidence"), list) else []
    reason = value.get("reason")
    verdict = {
        "verdict": kind,
        "severity": severity,
        "evidence": [e for e in evidence[:vocab.MAX_EVIDENCE] if evidence_ok(e, checker)],
        "reason": redact_reason(reason, checker) if isinstance(reason, str) else "",
        "arbiterFamily": _arbiter_family(value.get("arbiterFamily")),
        "pass": n,
    }
    if isinstance(value.get("at"), str) and ISO_Z_RE.match(value["at"]):
        verdict["at"] = value["at"]
    if value.get("proposed") in vocab.VERDICTS:
        verdict["proposed"] = value["proposed"]
    rejected = value.get("rejected")
    if isinstance(rejected, str) and rejected.strip():
        verdict["rejected"] = redact_reason(rejected, checker)
    if value.get("missing") is True:
        verdict["missing"] = True
    return verdict


def _arbiter_passes(state):
    """``arbiter.passes`` as a list of dicts, or ``[]`` (absent or malformed)."""
    record = state.get("arbiter")
    passes = record.get("passes") if isinstance(record, dict) else None
    return [p for p in passes if isinstance(p, dict)] if isinstance(passes, list) else []


def arbiter_verdicts(state, checker=None):
    """``{dedupe_key: verdict}`` from ``arbiter.passes[].verdicts``, each item's
    full ``verdict`` object re-validated by :func:`finding_verdict`. Within a pass
    the first item for a key counts (``arbiter._verdicts_by_key``); across passes
    the latest pass wins."""
    found = {}
    for entry in _arbiter_passes(state):
        this_pass = {}
        items = entry.get("verdicts")
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and dedupe_key(item) not in this_pass:
                verdict = finding_verdict(item.get("verdict"), checker)
                if verdict is not None:
                    this_pass[dedupe_key(item)] = verdict
        found.update(this_pass)
    return found


def reattach_verdicts(findings, state, checker=None):
    """Give each entry the verdict the arbiter recorded for its dedupe key
    (:func:`arbiter_verdicts`), over any it carried: the pass record is the
    arbiter's own, so it wins (REQ-723 BR-11). The workflow engine records
    ``verify`` after ``arbiter.py record`` has run, so a finding the earlier
    ``verify`` did not hold has its verdict only there. A state with no
    ``arbiter`` loads nothing."""
    if "arbiter" not in state:
        return findings
    by_key = arbiter_verdicts(state, checker)
    for entry in findings:
        verdict = by_key.get(dedupe_key(entry))
        if verdict is not None:
            entry["verdict"] = dict(verdict, evidence=list(verdict["evidence"]))
    return findings


def adversary_summary(state):
    """The run-outcome line's ``adversary`` object (REQ-740 BR-11), or None when the
    state has no ``specAttack`` key, which is every state written before REQ-740.
    ``spec_attack.summary`` owns the object and its counts; it is loaded only when
    the key is there, so a pre-REQ-740 line is built exactly as before."""
    if "specAttack" not in state:
        return None
    return _sibling("spec_attack").summary(state)


def innovate_summary(state):
    """The run-outcome line's ``innovate`` object (REQ-741 BR-21, ADR-10), or None when
    the state has no ``innovate`` key, which is every state written before REQ-741 and
    every REQ that never ran a bake-off. ``innovate.summary`` owns the object: its keys
    (``run``, ``stances``, ``entries``, ``recommendation``, ``pick``, ``match``,
    ``outcome``) are all strings, none is ``status`` and none is a key the line names
    elsewhere. It is loaded only when the key is there, so any other line is built
    exactly as before."""
    if "innovate" not in state:
        return None
    return _sibling("innovate").summary(state)


def arbiter_summary(state):
    """The run-outcome line's ``arbiter`` object (REQ-723 BR-14), or None when the
    state has no ``arbiter`` record, which is every state written before REQ-723.

    Every value is a string. ``passes`` counts the pass records with an outcome
    (``ran`` or ``skipped``; a ``pending`` one, a run that ended between ``scope``
    and ``record``, has none). The verdict counts are summed over every pass that
    ran from its ``counts`` (``cannotDecide`` and ``rejected`` count how an
    ``upheld`` came about, so they are inside ``upheld``, not beside it).
    ``skipped`` lists each skipped pass as ``<pass>:<reason>``, comma-joined in
    pass order (pass 1 ran and pass 2 found nothing to judge reads
    ``2:no-blocking-findings``), with ``-`` for a reason outside
    ``arbiter.SKIP_REASONS``, and is ``-`` when no pass was skipped.
    """
    if not isinstance(state.get("arbiter"), dict):
        return None
    vocab = _sibling("arbiter")
    passes = 0
    totals = dict.fromkeys(ARBITER_COUNTS, 0)
    skipped = []
    for entry in _arbiter_passes(state):
        n, status = entry.get("pass"), entry.get("status")
        if type(n) is not int or n not in vocab.PASSES or status not in ("ran", "skipped"):
            continue
        passes += 1
        if status == "skipped":
            reason = entry.get("reason")
            skipped.append("%d:%s" % (n, reason if reason in vocab.SKIP_REASONS else "-"))
            continue
        counts = entry.get("counts") if isinstance(entry.get("counts"), dict) else {}
        for key in ARBITER_COUNTS:
            totals[key] += as_int(counts.get(key)) or 0
    summary = {"passes": str(passes)}
    summary.update((key, str(totals[key])) for key in ARBITER_COUNTS)
    summary["skipped"] = ",".join(skipped) or "-"
    summary["refutedClasses"] = _verdict_classes(state, "refuted")
    summary["downgradedClasses"] = _verdict_classes(state, "downgraded")
    return summary


def _verdict_classes(state, kind):
    """BR-14's "per class": the distinct classes of the ``verify`` findings whose
    final verdict is a stood ``kind`` (never one marked rejected or missing),
    sorted and comma-joined, or ``-``. A class is a validated token
    (:func:`finding_class`), so the flat line stays awk-readable."""
    found = set()
    for finding in _findings(state):
        verdict = finding.get("verdict")
        if (isinstance(verdict, dict) and verdict.get("verdict") == kind
                and "rejected" not in verdict and "missing" not in verdict):
            found.add(finding_class(finding))
    return ",".join(sorted(found)) or "-"


def carry_forward(findings, prior, checker=None):
    """Keep what an earlier record knew about each finding (REQ-722 BR-8, REQ-723 BR-11).

    For every new entry, the first earlier entry with the same :func:`dedupe_key`
    supplies ``disposition`` when the new one has none, ``declineReason`` when
    both are ``declined`` and the new one gives no reason, its ``source``
    members, which join the new entry's: who raised a finding never shrinks,
    ``mustFix: true``, which never shrinks either, and the arbiter's
    ``verdict`` when the new one has none, and its ``repo`` when the new one has
    none, so a re-record cannot move a sibling repo's finding into the primary
    repo (REQ-723 BR-5). ``unresolved`` (a pass-2 ``upheld``
    finding left unfixed, REQ-723 ADR-7) is carried as any disposition is.
    The earlier values are re-validated, since the state file is data, against
    ``checker`` when there is one, so a citation that checks out is kept whole.
    """
    earlier = {}
    for entry in prior if isinstance(prior, list) else []:
        if isinstance(entry, dict):
            earlier.setdefault(dedupe_key(entry), entry)
    for entry in findings:
        old = earlier.get(dedupe_key(entry))
        if old is None:
            continue
        old = finding_extras(old, checker)
        if "source" in old:
            entry["source"] = sorted(set(entry.get("source", [])) | set(old["source"]))
        if "disposition" not in entry and "disposition" in old:
            entry["disposition"] = old["disposition"]
        if old.get("mustFix") is True:
            entry["mustFix"] = True
        if ("declineReason" not in entry and "declineReason" in old
                and entry.get("disposition") == old.get("disposition") == "declined"):
            entry["declineReason"] = old["declineReason"]
        if "verdict" not in entry and "verdict" in old:
            entry["verdict"] = old["verdict"]
        if "repo" not in entry and "repo" in old:
            entry["repo"] = old["repo"]
    return findings


def _is_cross_family(finding):
    sources = finding_sources(finding.get("source")) if "source" in finding else None
    return bool(sources) and _sibling("cross_family").SOURCE in sources


def _is_fixed(finding):
    """A disposition, when there is one, decides; otherwise the R3 ``fixed`` flag."""
    if "disposition" in finding:
        return finding.get("disposition") == "fixed"
    return finding.get("fixed") is True


def cross_family_counts(state):
    """``{findings, cross_only, fixed, declined}`` over ``verify.findings``: the
    findings whose ``source`` names the cross-family reviewer, those it alone
    raised (the panel did not), and how many were fixed and declined."""
    found = [f for f in _findings(state) if _is_cross_family(f)]
    only = [f for f in found if finding_sources(f.get("source")) == [_sibling("cross_family").SOURCE]]
    return {
        "findings": len(found),
        "cross_only": len(only),
        "fixed": sum(1 for f in found if _is_fixed(f)),
        "declined": sum(1 for f in found if f.get("disposition") == "declined"),
    }


def sync_declined(data):
    """Derive each ``crossFamilyReview.<repo>.declinedCount`` from ``verify``.

    A skipped review raised nothing, so it declined nothing. A cross-family
    finding comes only from a repo whose review ran, so when exactly one repo
    ran, every declined one is that repo's. With two or more, a finding does not
    name its repo, so their counts are left as they are (``verify`` still has
    the run's total, which the run-outcome line reports).
    """
    reviews = data.get("crossFamilyReview")
    if not isinstance(reviews, dict):
        return
    records = [r for r in reviews.values() if isinstance(r, dict)]
    ran = [r for r in records if r.get("status") == "ran"]
    declined = cross_family_counts(data)["declined"] if len(ran) == 1 else None
    for record in records:
        if record.get("status") != "ran":
            record["declinedCount"] = 0
        elif declined is not None:
            record["declinedCount"] = declined


def cross_family_summary(state):
    """The run-outcome line's ``crossFamily`` object, or None when the state has
    nothing for it: no ``crossFamilyReview`` record and no finding with a
    ``source``, which is every state written before REQ-722 (AC-15).

    Every value is a string: the counts from :func:`cross_family_counts`, then
    ``repos``, mapping each valid repo id to its ``status`` and ``reason``
    (``-`` when the record has none, or one outside the vocabulary).
    """
    reviews = state.get("crossFamilyReview")
    reviews = reviews if isinstance(reviews, dict) else {}
    if not reviews and not any("source" in f for f in _findings(state)):
        return None
    counts = cross_family_counts(state)
    if not reviews and not counts["findings"]:
        return None
    cf = _sibling("cross_family")
    repos = {}
    for repo in sorted(r for r in reviews if isinstance(r, str) and REPO_ID_RE.match(r)):
        record = reviews[repo] if isinstance(reviews[repo], dict) else {}
        status = record.get("status") if record.get("status") in cf.REVIEW_STATUSES else "-"
        reason = record.get("reason")
        reason = reason if status == "skipped" and reason in cf.SKIP_REASONS else "-"
        repos[repo] = {"status": status, "reason": reason}
    summary = {key: str(counts[key]) for key in CROSS_FAMILY_COUNTS}
    summary["repos"] = repos
    return summary


def _phase_of(entry):
    phase = entry.get("phase")
    if isinstance(phase, bool) or not isinstance(phase, int) or phase not in PHASES:
        return None
    return phase


def _whole(when):
    """``when`` to the whole second, or None."""
    return when.replace(microsecond=0) if when is not None else None


def phase_intervals(started_at, history, warnings=None):
    """``[(phase, start, end)]`` for the completed, non-skipped phases of ``history``, as
    timezone-aware datetimes, in history order (REQ-742 BR-2, BR-3).

    The history is read in its written order, with a cursor that starts at
    ``started_at``. A completion entry (a ``phase`` 0–8 and a ``completedAt``) yields
    ``(phase, cursor, completedAt)`` unless it is ``"skipped": "lite"``, and moves the
    cursor to its ``completedAt``; an ``{"event": "escalated"}`` entry moves the cursor
    to its ``at`` and yields nothing. Intervals are wall-clock: idle time between
    sessions is in them, once. A timestamp that does not parse, or an end before the
    cursor, yields nothing and appends one line to ``warnings`` (BR-6); a backwards end
    still moves the cursor, an unparseable one does not. A ``started_at`` that is
    absent or does not parse drops only the first interval: the first usable entry
    sets the cursor and yields nothing (BR-6), with one warning when it was given but
    malformed. Every timestamp is taken to the whole second, so the seconds summed per
    phase add up to the run's whole-second span exactly (AC-1). The one interval rule:
    :func:`phase_seconds` sums it, and the exec engine's transcript reader
    (``tools/adlc/usage_record.py``) attributes usage by it."""
    warnings = warnings if warnings is not None else []
    if not isinstance(history, list):
        return []
    cursor = _whole(_parse_iso(started_at))
    if cursor is None and started_at is not None and history:
        warnings.append("phaseSeconds: startedAt is not a timestamp; the first interval is dropped")
    out = []
    for index, entry in enumerate(history):
        if not isinstance(entry, dict):
            continue
        if entry.get("event") == "escalated":
            at = _whole(_parse_iso(entry.get("at")))
            if at is None:
                warnings.append(f"phaseSeconds: history entry {index} (escalated) has no usable 'at'")
            else:
                cursor = at
            continue
        phase = _phase_of(entry)
        if phase is None or "completedAt" not in entry:
            continue
        end = _whole(_parse_iso(entry.get("completedAt")))
        if end is None:
            warnings.append(f"phaseSeconds: history entry {index} (phase {phase}) "
                            "has a completedAt that is not a timestamp; dropped")
            continue
        if cursor is None:
            pass  # no start: this entry only starts the next interval (BR-6)
        elif end < cursor:
            warnings.append(f"phaseSeconds: history entry {index} (phase {phase}) "
                            "ends before the entry before it; dropped")
        elif entry.get("skipped") != "lite":
            out.append((phase, cursor, end))
        cursor = end
    return out


def phase_seconds(started_at, history, warnings=None):
    """``{phase: seconds}``: :func:`phase_intervals` summed per phase, so a phase
    completed twice (a resume, an escalation) reports one total. Seconds are whole,
    truncated."""
    seconds = {}
    for phase, start, end in phase_intervals(started_at, history, warnings):
        seconds[phase] = seconds.get(phase, 0) + int((end - start).total_seconds())
    return seconds


def _history_source(state, state_path=None):
    """``(startedAt, phaseHistory)`` for :func:`phase_seconds` (REQ-742 BR-1, ADR-3).

    This copy's own when it holds a ``phaseHistory`` list. Otherwise the worktree
    copy's: in a solo run both keys reach the primary-path copy only through R4 at
    Phase 8, so a ``pr-ready``, ``blocked`` or ``failed`` line would carry none. The
    worktree copy is ``repos[<primary>].worktree`` (an absolute path) joined with
    ``.adlc/specs/<this file's directory name>/pipeline-state.json``, read and never
    written; one that is absent or unreadable gives ``(None, None)``."""
    if isinstance(state.get("phaseHistory"), list):
        return state.get("startedAt"), state["phaseHistory"]
    if not state_path:
        return None, None
    entry = _primary_repo(state)
    worktree = entry.get("worktree") if isinstance(entry, dict) else None
    if not isinstance(worktree, str) or not os.path.isabs(worktree):
        return None, None
    spec_dir = os.path.basename(os.path.dirname(os.path.abspath(state_path)))
    other = os.path.join(worktree, ".adlc", "specs", spec_dir, "pipeline-state.json")
    if os.path.abspath(other) == os.path.abspath(state_path):
        return None, None
    try:
        copy = read_state(other, missing_ok=True)
    except RunOutcomeError:
        return None, None
    if not isinstance(copy, dict) or not isinstance(copy.get("phaseHistory"), list):
        return None, None
    return copy.get("startedAt"), copy["phaseHistory"]


def valid_usage_entry(entry):
    """True when ``entry`` is an ``agentUsage`` entry as REQ-742 defines it."""
    if not isinstance(entry, dict) or _phase_of(entry) is None:
        return False
    if not isinstance(entry.get("agent"), str) or not AGENT_NAME_RE.match(entry["agent"]):
        return False
    tokens = entry.get("tokens")
    return tokens is None or (isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0)


def phase_agents(usage):
    """``{phase: (agents, tokens|None)}`` from ``agentUsage`` (REQ-742 BR-4): the
    number of valid entries per phase and their token sum, ``None`` when any entry
    of that phase has ``tokens: null``. Invalid entries are skipped."""
    out = {}
    for entry in usage if isinstance(usage, list) else []:
        if not valid_usage_entry(entry):
            continue
        phase = entry["phase"]
        agents, tokens = out.get(phase, (0, 0))
        add = entry.get("tokens")
        tokens = None if tokens is None or add is None else tokens + add
        out[phase] = (agents + 1, tokens)
    return out


def panel_skips(state):
    """The run-outcome line's ``panelSkips`` object (REQ-745 BR-8), or None when
    ``verify.panel`` is absent or not a non-empty list (a state written before REQ-745,
    read as a run that dispatched the whole panel). Per routable reviewer, in
    ROUTABLE_AGENTS order, the count of its entries recorded ``skipped``, summed over
    repos, as a decimal string; an entry that is not such a record counts nowhere."""
    verify = state.get("verify") if isinstance(state.get("verify"), dict) else {}
    panel = verify.get("panel")
    if not isinstance(panel, list) or not panel:
        return None
    counts = dict.fromkeys(ROUTABLE_AGENTS, 0)
    for entry in panel:
        if not isinstance(entry, dict) or entry.get("status") != "skipped":
            continue
        agent = entry.get("agent")
        if isinstance(agent, str) and agent in counts:
            counts[agent] += 1
    return {agent: str(counts[agent]) for agent in ROUTABLE_AGENTS}


def build_record(state, terminal, engine, reason="", req=None, now=None, state_path=None,
                 warnings=None):
    """The RunOutcome dict for ``state`` — every value a string, keys in KEYS order.

    ``state_path`` is where ``state`` was read from, so :func:`_history_source` can
    find the worktree copy; ``warnings`` collects the ``phaseSeconds`` lines for
    stderr (REQ-742 BR-6)."""
    if terminal not in TERMINALS:
        raise UsageError(f"--terminal must be one of {', '.join(TERMINALS)}")
    if engine not in ENGINES:
        raise UsageError(f"--engine must be one of {', '.join(ENGINES)}")
    if terminal == "rejected" and engine != REJECTED_ENGINE:
        raise UsageError(f"--terminal rejected is written by --engine {REJECTED_ENGINE} only")
    now = now or datetime.datetime.now(datetime.timezone.utc)
    state = state if isinstance(state, dict) else {}

    req_id = state.get("req") if isinstance(state.get("req"), str) else (req or "")
    req_id = req_id if REQ_ID_RE.match(req_id or "") else "-"

    harness = state.get("harness") if isinstance(state.get("harness"), dict) else {}
    version = harness.get("version") if isinstance(harness.get("version"), str) else ""
    sha = harness.get("sha") if isinstance(harness.get("sha"), str) else ""

    if terminal in ("blocked", "failed"):
        blocked = normalize_blocked_reason(reason)
        if blocked in EXEC_ONLY_REASONS and engine != REJECTED_ENGINE:
            # A session writes its own line through a fence, with any reason token: one
            # that only the exec engine may write reads `other` from anyone else, so an
            # operator's abort cannot be forged in the log (REQ-719).
            blocked = "other"
    elif terminal == "rejected":
        # A declined PR is neither a halt nor a close-out: no reason, whatever
        # the state's closeOut says (BR-18). The operator's text stays in the
        # approval ledger, never in this log.
        blocked = ""
    else:
        close_out = state.get("closeOut") if isinstance(state.get("closeOut"), dict) else {}
        blocked = "close-out-failed" if close_out.get("status") == "failed" else ""

    verify = state.get("verify") if isinstance(state.get("verify"), dict) else {}
    loops = as_int(verify.get("loops"))
    findings = _findings(state)
    counts = {s: 0 for s in SEVERITIES}
    for f in findings:
        counts[normalize_severity(f.get("severity"))] += 1

    lessons = state.get("lessons") if isinstance(state.get("lessons"), dict) else {}
    acked = lessons.get("acknowledged") if isinstance(lessons.get("acknowledged"), dict) else {}

    written = state.get("lessonsWritten")
    if written == "NO_ENTRY":
        lessons_written = "NO_ENTRY"
    else:
        lessons_written = ",".join(_ids(written))

    started = _parse_iso(state.get("startedAt"))
    elapsed = str(max(int((now - started).total_seconds()), 0)) if started else "-"

    record = {
        "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "skill": "proceed",
        "step": "run-outcome",
        "req": req_id,
        "repo": redact(_repo_name(state)),
        "engine": engine,
        "toolkit_version": redact(version) if VERSION_RE.match(version) else "-",
        "toolkit_sha": sha if SHA_RE.match(sha) else "-",
        "terminal": terminal,
        "blocked_reason": blocked,
        "validate_retries": str(validate_retries(state.get("validateAttempts"))),
        "verify_loops": str(loops if loops is not None else 0),
        "findings_critical": str(counts["Critical"]),
        "findings_major": str(counts["Major"]),
        "findings_minor": str(counts["Minor"]),
        "findings_nit": str(counts["Nit"]),
        "finding_classes": ",".join(finding_class(f) for f in findings),
        "lessons_cited": ",".join(_ids(acked.get("ids"))),
        "lessons_written": lessons_written,
        "elapsed_s": elapsed,
    }
    hist_started, history = _history_source(state, state_path)
    seconds = phase_seconds(hist_started, history, warnings)
    if seconds:
        record["phaseSeconds"] = {str(p): str(seconds[p]) for p in sorted(seconds)}
    agents = phase_agents(state.get("agentUsage"))
    if agents:
        record["phaseAgents"] = {
            str(p): {"agents": str(agents[p][0]),
                     "tokens": "-" if agents[p][1] is None else str(agents[p][1])}
            for p in sorted(agents)}
    skips = panel_skips(state)
    if skips is not None:
        record["panelSkips"] = skips
    innovate = innovate_summary(state)
    if innovate is not None:
        record["innovate"] = innovate
    adversary = adversary_summary(state)
    if adversary is not None:
        record["adversary"] = adversary
    cross = cross_family_summary(state)
    if cross is not None:
        record["crossFamily"] = cross
    arbiter = arbiter_summary(state)
    if arbiter is not None:
        record["arbiter"] = arbiter
    return {k: record[k] for k in KEYS if k in record}


def encode(record):
    """One line of compact JSON; ``ensure_ascii`` keeps it a single line."""
    return json.dumps(record, ensure_ascii=True, separators=(",", ":"))


def normalize_findings(raw, checker=None):
    """The ``verify.findings`` entries for a list of consolidated findings. The
    REQ-722 fields follow the REQ-648 ones, each only when given and valid
    (:func:`finding_extras`), so a finding without them is written as before.
    ``line`` is kept when it is a 1-based integer (never a bool), so the PR
    section and ``cross_family.py check-dispositions`` can name ``file:line``."""
    if not isinstance(raw, list):
        raise UsageError("--findings must be a JSON array of finding objects")
    out = []
    for f in raw:
        if not isinstance(f, dict):
            raise UsageError("--findings must be a JSON array of finding objects")
        entry = {
            "severity": normalize_severity(f.get("severity")),
            "file": f.get("file") if isinstance(f.get("file"), str) else "",
            "title": f.get("title") if isinstance(f.get("title"), str) else "",
            "class": finding_class(f),
            "fixed": f.get("fixed") is True,
        }
        lesson = f.get("lessonId")
        if isinstance(lesson, str) and LESSON_ID_RE.match(lesson):
            entry["lessonId"] = lesson
        line = f.get("line")
        if isinstance(line, int) and not isinstance(line, bool) and line >= 1:
            entry["line"] = line
        entry.update(finding_extras(f, checker, with_verdict=False))
        out.append(entry)
    return out


# --- state I/O ----------------------------------------------------------------

def read_state(path, missing_ok=False):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        if missing_ok:
            return None
        # BUG-289: a session read the bare message as a failed setup and ended its run. The
        # line says what it means and what to do; nothing is created here, because the file's
        # first writer decides fresh or resume (Step 0 item 7).
        raise RunOutcomeError(f"state file not found: {path} (nothing recorded, and not a "
                              "blocker: Step 0's lessons fence creates this file, so if that "
                              "fence has not run, run it, then this one again)")
    except (OSError, ValueError) as exc:
        raise RunOutcomeError(f"cannot read state file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RunOutcomeError(f"state file {path} is not a JSON object")
    return data


def write_state(path, data):
    directory = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(directory):
        raise RunOutcomeError(f"state directory does not exist: {directory}")
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory,
                                         prefix=".pipeline-state.", suffix=".tmp", delete=False)
    try:
        with handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(handle.name, path)
    except OSError as exc:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise RunOutcomeError(f"cannot write state file {path}: {exc}") from exc


def _update(path, mutate):
    data = read_state(path)
    mutate(data)
    write_state(path, data)
    return data


def read_harness(toolkit_root):
    """``{version, sha}`` of the toolkit at ``toolkit_root``; ``-`` when unresolvable."""
    version = "-"
    try:
        with open(os.path.join(toolkit_root, "VERSION"), encoding="utf-8") as handle:
            candidate = handle.read().strip()
        if VERSION_RE.match(candidate):
            version = candidate
    except OSError:
        pass
    sha = "-"
    # Only ToolkitRoot's OWN checkout counts: `git -C` walks up, so a root with
    # no `.git` (the plugin cache copy) inside a git-tracked HOME would
    # otherwise report the enclosing repo's sha. A linked worktree's `.git` is
    # a file, hence `exists`, not `isdir`.
    if os.path.isdir(toolkit_root) and os.path.exists(os.path.join(toolkit_root, ".git")):
        try:
            out = subprocess.run(["git", "-C", toolkit_root, "rev-parse", "--short", "HEAD"],
                                 capture_output=True, text=True, timeout=10)
            candidate = out.stdout.strip()
            if out.returncode == 0 and SHA_RE.match(candidate):
                sha = candidate
        except (OSError, subprocess.SubprocessError):
            pass
    return {"version": version, "sha": sha}


# --- commands -----------------------------------------------------------------

def cmd_emit(args):
    state = read_state(args.state, missing_ok=bool(args.req))
    if state is None:
        state = {}
    warnings = []
    line = encode(build_record(state, args.terminal, args.engine, args.reason or "", args.req,
                               state_path=args.state, warnings=warnings))
    for warning in warnings:
        print(f"run-outcome: {warning}", file=sys.stderr)
    print(line)
    return 0


RUN_KEYS = ("validateAttempts", "verify", "lessonsWritten", "crossFamilyReview", "arbiter", "specAttack",
            "agentUsage")


def cmd_record_harness(args):
    result = {}

    def mutate(data):
        if args.fresh:
            for key in RUN_KEYS:
                data.pop(key, None)
        current = data.get("harness")
        if args.fresh or not (isinstance(current, dict) and "version" in current and "sha" in current):
            data["harness"] = read_harness(args.toolkit_root)
        result.update(data["harness"])

    _update(args.state, mutate)
    print(f"harness: {result.get('version', '-')} {result.get('sha', '-')}")
    return 0


def cmd_record_validate(args):
    attempt = as_int(args.attempt)
    if not attempt:
        raise UsageError("--attempt must be a positive integer")
    key = f"phase{args.phase}"

    def mutate(data):
        attempts = data.get("validateAttempts")
        if not isinstance(attempts, dict):
            attempts = {}
        attempts[key] = max(as_int(attempts.get(key)) or 0, attempt)
        attempts.setdefault("phase1", 0)
        attempts.setdefault("phase3", 0)
        data["validateAttempts"] = attempts

    data = _update(args.state, mutate)
    print(f"validateAttempts: phase1={data['validateAttempts']['phase1']} "
          f"phase3={data['validateAttempts']['phase3']}")
    return 0


def cmd_record_verify(args):
    try:
        if args.findings == "-":
            raw = json.load(sys.stdin)
        else:
            with open(args.findings, encoding="utf-8") as handle:
                raw = json.load(handle)
    except (OSError, ValueError) as exc:
        raise UsageError(f"--findings is not readable JSON: {exc}") from exc
    checker = decline_checker(args.state)
    findings = normalize_findings(raw, checker)
    loops = None
    if args.loops is not None:
        loops = as_int(args.loops)
        if loops is None:
            raise UsageError("--loops must be a non-negative integer")

    def mutate(data):
        current = data.get("verify") if isinstance(data.get("verify"), dict) else {}
        kept = as_int(current.get("loops"))
        data["verify"] = {
            "findings": reattach_verdicts(carry_forward(findings, current.get("findings"), checker),
                                          data, checker),
            "loops": loops if loops is not None else (kept if kept is not None else 0),
            "consolidatedAt": _iso_now(),
        }
        if "panel" in current:
            # REQ-745: panel_route.py owns `verify.panel`; re-recording findings keeps it.
            data["verify"]["panel"] = current["panel"]
        sync_declined(data)

    data = _update(args.state, mutate)
    v = data["verify"]
    fixed = sum(1 for f in v["findings"] if f["fixed"])
    print(f"verify: {len(v['findings'])} finding(s), {fixed} fixed, loops={v['loops']}")
    return 0


def _family_arg(value, flag):
    try:
        return _sibling("model_family").parse_family(value)
    except ValueError as exc:
        raise UsageError(f"{flag}: {exc}") from exc


def cmd_record_cross_family(args):
    cf = _sibling("cross_family")
    if not REPO_ID_RE.match(args.repo or ""):
        raise UsageError("--repo must be a repo id: 1 to 64 of A-Z a-z 0-9 . _ -")
    if args.status not in cf.REVIEW_STATUSES:
        raise UsageError(f"--status must be one of {', '.join(cf.REVIEW_STATUSES)}")
    if args.status == "skipped":
        if args.reason not in cf.SKIP_REASONS:
            raise UsageError(f"--status skipped needs --reason, one of {', '.join(cf.SKIP_REASONS)}")
    elif args.reason is not None:
        raise UsageError("--reason is given only with --status skipped")
    implementer = _family_arg(args.implementer, "--implementer")
    reviewer = _family_arg(args.reviewer, "--reviewer")
    counts = {}
    for flag, value in (("--findings", args.findings), ("--dropped", args.dropped)):
        n = as_int(value) if value is not None else 0
        if n is None:
            raise UsageError(f"{flag} must be a non-negative integer")
        counts[flag] = n
    if args.status == "skipped" and counts["--findings"]:
        raise UsageError("a skipped review has no findings: --findings must be 0")

    record = {"status": args.status}
    if args.status == "skipped":
        record["reason"] = args.reason
    record.update({
        "implementerFamily": implementer,
        "reviewerFamily": reviewer,
        "findingCount": counts["--findings"],
        "droppedCount": counts["--dropped"],
        "declinedCount": 0,
    })

    def mutate(data):
        reviews = data.get("crossFamilyReview")
        if not isinstance(reviews, dict):
            reviews = {}
        reviews[args.repo] = record
        data["crossFamilyReview"] = reviews
        sync_declined(data)

    data = _update(args.state, mutate)
    written = data["crossFamilyReview"][args.repo]
    print(f"crossFamilyReview: {args.repo} {written['status']}"
          + (f" {written['reason']}" if "reason" in written else "")
          + f", {written['findingCount']} finding(s), {written['droppedCount']} dropped")
    return 0


def cmd_record_phase(args):
    if args.fresh and not args.start:
        raise UsageError("--fresh goes with --start")
    if args.start:
        if args.phase is not None or args.name is not None:
            raise UsageError("--start takes no --phase or --name")
        result = {}

        def start(data):
            if args.fresh:
                data.pop("phaseHistory", None)
                data.pop("agentUsage", None)
            if args.fresh or _parse_iso(data.get("startedAt")) is None:
                data["startedAt"] = _iso_now()
            result["at"] = data["startedAt"]

        _update(args.state, start)
        print(f"startedAt: {result['at']}")
        return 0
    if args.phase is None or args.name is None:
        raise UsageError("record-phase needs --phase and --name, or --start")
    phase = as_int(args.phase)
    if phase is None or phase not in PHASES:
        raise UsageError("--phase must be a phase number, 0 to 8")
    name = PHASE_NAME_CUT_RE.sub(" ", args.name or "").strip()[:PHASE_NAME_MAX]
    if not name:
        raise UsageError("--name must name the phase")
    entry = {"phase": phase, "name": name, "completedAt": _iso_now()}

    def mutate(data):
        history = data.get("phaseHistory")
        data["phaseHistory"] = (history if isinstance(history, list) else []) + [entry]

    _update(args.state, mutate)
    print(f"phaseHistory: phase {phase} ({name}) completed at {entry['completedAt']}")
    return 0


def cmd_record_agent_usage(args):
    try:
        if args.entries == "-":
            raw = json.load(sys.stdin)
        else:
            with open(args.entries, encoding="utf-8") as handle:
                raw = json.load(handle)
    except (OSError, ValueError) as exc:
        raise UsageError(f"--entries is not readable JSON: {exc}") from exc
    if not isinstance(raw, list):
        raise UsageError("--entries must be a JSON array of {phase, agent, tokens} objects")
    for index, entry in enumerate(raw):
        if not valid_usage_entry(entry):
            raise UsageError(f"--entries item {index} is not {{phase: 0-8, agent: "
                             "[a-z0-9][a-z0-9._-]{0,63}, tokens: a non-negative integer or null}; "
                             "nothing recorded")
    if args.replace is not None and not AGENT_NAME_RE.match(args.replace):
        raise UsageError("--replace must be an agent name: [a-z0-9][a-z0-9._-]{0,63}")
    at = _iso_now()
    entries = [{"phase": e["phase"], "agent": e["agent"], "tokens": e.get("tokens"), "at": at}
               for e in raw]
    result = {}

    def mutate(data):
        usage = data.get("agentUsage")
        usage = usage if isinstance(usage, list) else []
        if args.replace is not None:
            usage = [u for u in usage if not (isinstance(u, dict) and u.get("agent") == args.replace)]
        data["agentUsage"] = usage + entries
        result["total"] = len(data["agentUsage"])

    _update(args.state, mutate)
    print(f"agentUsage: {len(entries)} entr{'y' if len(entries) == 1 else 'ies'} recorded, "
          f"{result['total']} in all")
    return 0


def cmd_record_carry(args):
    source = read_state(args.source)
    carried = []

    def mutate(data):
        for key, value in source.items():
            if key not in data:
                data[key] = value
                carried.append(key)

    _update(args.state, mutate)
    print("carried: " + (", ".join(carried) if carried else "(nothing — every key already present)"))
    return 0


def cmd_record_lessons_written(args):
    if args.no_entry:
        value = "NO_ENTRY"
    else:
        value = _ids(args.ids or "")
        bad = [t for t in (args.ids or "").split(",") if t.strip() and not LESSON_ID_RE.match(t.strip())]
        if bad:
            raise UsageError(f"--ids holds a value that is not a LESSON-nnn id: {bad[0]!r}")

    def mutate(data):
        data["lessonsWritten"] = value

    _update(args.state, mutate)
    print("lessonsWritten: " + (value if isinstance(value, str) else (",".join(value) or "(none)")))
    return 0


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _parser():
    p = _Parser(prog="run_outcome.py", add_help=False)
    sub = p.add_subparsers(dest="command", parser_class=_Parser)
    e = sub.add_parser("emit", add_help=False)
    e.add_argument("--state", required=True)
    e.add_argument("--terminal", required=True)
    e.add_argument("--engine", required=True)
    e.add_argument("--reason", default="")
    e.add_argument("--req")
    h = sub.add_parser("record-harness", add_help=False)
    h.add_argument("--state", required=True)
    h.add_argument("--toolkit-root", required=True)
    h.add_argument("--fresh", action="store_true")
    v = sub.add_parser("record-validate", add_help=False)
    v.add_argument("--state", required=True)
    v.add_argument("--phase", required=True, choices=("1", "3"))
    v.add_argument("--attempt", required=True)
    f = sub.add_parser("record-verify", add_help=False)
    f.add_argument("--state", required=True)
    f.add_argument("--findings", required=True)
    f.add_argument("--loops")
    w = sub.add_parser("record-lessons-written", add_help=False)
    w.add_argument("--state", required=True)
    group = w.add_mutually_exclusive_group(required=True)
    group.add_argument("--ids")
    group.add_argument("--no-entry", action="store_true")
    ph = sub.add_parser("record-phase", add_help=False)
    ph.add_argument("--state", required=True)
    ph.add_argument("--phase")
    ph.add_argument("--name")
    ph.add_argument("--start", action="store_true")
    ph.add_argument("--fresh", action="store_true")
    au = sub.add_parser("record-agent-usage", add_help=False)
    au.add_argument("--state", required=True)
    au.add_argument("--entries", required=True)
    au.add_argument("--replace")
    c = sub.add_parser("record-carry", add_help=False)
    c.add_argument("--state", required=True)
    c.add_argument("--from", dest="source", required=True)
    x = sub.add_parser("record-cross-family", add_help=False)
    x.add_argument("--state", required=True)
    x.add_argument("--repo", required=True)
    x.add_argument("--status", required=True)
    x.add_argument("--reason")
    x.add_argument("--implementer", required=True)
    x.add_argument("--reviewer", required=True)
    x.add_argument("--findings")
    x.add_argument("--dropped")
    return p


COMMANDS = {
    "emit": cmd_emit,
    "record-harness": cmd_record_harness,
    "record-validate": cmd_record_validate,
    "record-verify": cmd_record_verify,
    "record-lessons-written": cmd_record_lessons_written,
    "record-phase": cmd_record_phase,
    "record-agent-usage": cmd_record_agent_usage,
    "record-carry": cmd_record_carry,
    "record-cross-family": cmd_record_cross_family,
}


def main(argv=None):
    try:
        args = _parser().parse_args(argv)
        if args.command not in COMMANDS:
            raise UsageError("usage: run_outcome.py emit|record-harness|record-validate|"
                             "record-verify|record-lessons-written|record-phase|"
                             "record-agent-usage|record-carry|record-cross-family …")
        return COMMANDS[args.command](args)
    except UsageError as exc:
        print(f"run-outcome: {exc}", file=sys.stderr)
        return 2
    except RunOutcomeError as exc:
        print(f"run-outcome: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
