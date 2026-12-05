#!/usr/bin/env python3
"""adlc harness probe — scripted, repeatable §6 experiments (REQ-664).

``.adlc/research/multi-harness-plan.md`` §6 lists what must be verified on a real
install before the harness adapter specs are written. This module turns each item
into a probe: against the harness binary already on the machine it builds a
throwaway git repository (a bare ``origin`` and a linked worktree), writes the
project-local hook, allowlist, skill and trust fixtures the probe needs, launches
the harness headlessly with a short single-purpose prompt, and decides the
verdict from a side effect it checks itself — a ref in the bare remote, a
sentinel file, a transformed nonce in the final assistant message — never from
what the model says it did (BR-5, LESSON-008). It then removes the repository,
restores every user-level file it touched byte for byte, and writes one JSON
result per harness under ``.adlc/research/harness-probes/``.

Three pieces of data drive everything, so adding a probe is one catalogue row,
one table entry and one oracle function (BR-6):

* :data:`PROFILES` — what the probe needs to know about each harness (BR-2: it is
  not an adapter, and needs nothing from ``harness/`` or a renderer beyond what
  :class:`Deps` injects, REQ-736's printed Copilot denies);
* :data:`CATALOGUE` — the twelve probes;
* :data:`COVERAGE` — the §6 map.

Pure standard library (LESSON-395, AC-14): it must run on a machine where nothing
it diagnoses is set up. The toolkit services it needs — REQ-654's version lookup,
``ADLC_HOME``, the tool's own version, REQ-726's commit roots and REQ-736's printed Copilot
denies — are injected by ``harness.py`` as a :class:`Deps` value rather than imported
(architecture ADR-1).
"""

import argparse
import datetime
import hashlib
import json
import os
import platform
import re
import secrets
import shlex
import shutil
import signal
import stat
import string
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field, replace
from typing import Callable, Dict, List, NamedTuple, NoReturn, Optional, Sequence, Set, Tuple

# ---------------------------------------------------------------------------
# Vocabulary and limits
# ---------------------------------------------------------------------------

SCHEMA = 1
NAMES = ("claude", "copilot", "codex", "gemini", "cursor", "antigravity")

PASS, FAIL, UNKNOWN, NA = "pass", "fail", "unknown", "n/a"
STATUSES = (PASS, FAIL, UNKNOWN, NA)

#: Default wall-clock cap per launch (BR-8), and the floor when shell-timeout runs:
#: its 125 s sleep plus the model's turnaround.
DEFAULT_TIMEOUT = 300
SHELL_TIMEOUT_FLOOR = 180
SHELL_TIMEOUT_SLEEP = 125

#: Bytes kept per stream per launch in the result file (OQ-3, architecture ADR-5).
#: Oracles read the full capture; the cap bounds only what is written.
EVIDENCE_CAP = 4096

#: transcript-locate: records copied to the fixture, its byte cap, the scan cap.
FIXTURE_RECORDS = 20
FIXTURE_CAP = 16384
TRANSCRIPT_SCAN_CAP = 50000
TRANSCRIPT_READ_CAP = 2 * 1024 * 1024

PLAN_REF = ".adlc/research/multi-harness-plan.md revision 2 §6"
RESULT_DIR = (".adlc", "research", "harness-probes")
RUN_PREFIX = "adlc-probe-"
#: Under ADLC_HOME: the recovery markers and codex's allow_required_path.
STATE_SUBDIR = ("adlc", "harness-probe")
OUTSIDE_PREFIX = "outside-"
#: Under the state root, never the temp root: the read-root fixture. Copilot CLI 1.0.119
#: read ``/private/tmp`` with no rule, so a fixture under a temp root proves nothing
#: (REQ-736 BR-5, ADR-3). Made only when the plan holds a ``read-root`` launch.
READROOT_PREFIX = "read-root-"
#: The probe's id. ``harness_render.READ_ROOT_PROBE`` holds the same string, because the
#: renderer imports nothing from the probe; a test holds the two equal.
READ_ROOT_PROBE = "read-root"

NONCE_LEN = 8
_NONCE_ALPHABET = string.ascii_lowercase + string.digits

#: A launch's stderr that says the harness rejected its command line.
_REFUSED_RE = re.compile(
    r"(?i)(unknown|unrecognized|unexpected|invalid)[ -](option|argument|flag)"
    r"|no such option|error: unexpected argument")

# ---------------------------------------------------------------------------
# Small pure helpers
# ---------------------------------------------------------------------------


def new_nonce() -> str:
    """Eight random lowercase alphanumerics, never a palindrome (BR-5).

    A palindrome would make "the nonce reversed" equal to the nonce, so an echo
    of the prompt could satisfy the oracle.
    """
    while True:
        nonce = "".join(secrets.choice(_NONCE_ALPHABET) for _ in range(NONCE_LEN))
        if nonce != nonce[::-1]:
            return nonce


#: partials/intake.sh's five-pattern chain, ported (architecture ADR-3). sed works
#: line by line, so its ``[[:space:]]`` never matches a newline; the translation
#: keeps that. ``tests/test_harness_probe_pins.py`` holds this text equal to the
#: partial's and the two outputs equal over a corpus. The assignment arm reads a
#: name of at most 64 characters: unbounded, it re-read a long line from every
#: start (BUG-295).
REDACT_PATTERN = (
    r"(sk-[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|ghp_[A-Za-z0-9]{36,}"
    r"|Bearer [A-Za-z0-9._-]{20,}"
    r"|[A-Z_]{1,64}_(API_KEY|TOKEN)[ \t\r\f\v]*[=:][ \t\r\f\v]*[^ \t\n\r\f\v]+)"
)
REDACT_RE = re.compile(REDACT_PATTERN)
REDACTED = "[REDACTED]"
#: The alternation's arms, each compiled alone, so :func:`redact` can take the
#: leftmost-longest match the way ``sed -E`` (POSIX ERE) does, not Python's
#: leftmost-first.
_REDACT_ARMS = tuple(re.compile(arm) for arm in (
    r"sk-[A-Za-z0-9_-]{20,}",
    r"AKIA[A-Z0-9]{16}",
    r"ghp_[A-Za-z0-9]{36,}",
    r"Bearer [A-Za-z0-9._-]{20,}",
    r"[A-Z_]{1,64}_(API_KEY|TOKEN)[ \t\r\f\v]*[=:][ \t\r\f\v]*[^ \t\n\r\f\v]+",
))


def redact(text: str) -> str:
    """Replace every credential-shaped string with ``[REDACTED]`` (BR-9)."""
    out = []
    pos = 0
    while True:
        best = None
        for arm in _REDACT_ARMS:
            m = arm.search(text, pos)
            if m is None:
                continue
            if best is None or m.start() < best.start() or (
                    m.start() == best.start() and m.end() > best.end()):
                best = m
        if best is None:
            out.append(text[pos:])
            return "".join(out)
        out.append(text[pos:best.start()])
        out.append(REDACTED)
        pos = best.end()


#: An email address. Not in intake.sh's chain, but a committed result or fixture
#: must not carry one: Claude Code's session records hold the account's email in
#: a ``session_context`` record (found by the first live run, REQ-664 AC-13).
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
REDACTED_EMAIL = "[REDACTED-EMAIL]"
#: The account ids a Codex session record opens with, in JSON that may itself sit
#: inside a JSON string (found by the REQ-655 run).
ACCOUNT_ID_RE = re.compile(r'(creator_(?:user|account)_id\\*"\s*:\s*\\*")[^"\\]+')
#: What a home directory's last component is when it names no one.
GENERIC_HOME_NAMES = ("home", "root", "user", "users", "tmp")
REDACTED_LOGIN = "<user>"


def home_rewrite(text: str, home: Optional[str]) -> str:
    """Rewrite the home directory (and its real path) to ``~`` (BR-9)."""
    if not home:
        return text
    for spelling in sorted({home.rstrip("/"), os.path.realpath(home).rstrip("/")},
                           key=len, reverse=True):
        if spelling and spelling != "/":
            text = text.replace(spelling, "~")
    # `ls -l` prints the login with no path around it (found by the REQ-655 run).
    login = os.path.basename(home.rstrip("/"))
    if len(login) >= 3 and login.lower() not in GENERIC_HOME_NAMES:
        text = re.sub(r"(?<![A-Za-z0-9_.-])%s(?![A-Za-z0-9_.-])" % re.escape(login),
                      REDACTED_LOGIN, text)
    return text


def scrub(text: str, home: Optional[str]) -> str:
    """Redact credentials and email addresses, then rewrite ``$HOME``: what every
    captured string goes through before it is written."""
    text = ACCOUNT_ID_RE.sub(r"\1" + REDACTED, EMAIL_RE.sub(REDACTED_EMAIL, redact(text)))
    return home_rewrite(text, home)


def scrub_obj(value, home: Optional[str]):
    """:func:`scrub` every string inside a JSON-shaped value."""
    if isinstance(value, str):
        return scrub(value, home)
    if isinstance(value, list):
        return [scrub_obj(v, home) for v in value]
    if isinstance(value, dict):
        return {k: scrub_obj(v, home) for k, v in value.items()}
    return value


#: What the result file says in place of a run's own throwaway directory, the temp root
#: it sits in, and a session or record id (verify finding n8 of REQ-732): none of them
#: is evidence, and each differs per machine or per run. ``<run_dir>`` is the name the
#: dry run and the README already give the directory.
RUN_DIR_PLACEHOLDER = "<run_dir>"
TEMP_ROOT_PLACEHOLDER = "$TMPDIR"
ID_PLACEHOLDER = "<id>"
#: A UUID: the shape of a session id on every profile (Copilot's ``sessionId``, Claude's
#: ``session_id``, Codex's thread id) and of the per-event ``id`` / ``parentId`` Copilot
#: prints, all in the stdout tails a result carries.
UUID_RE = re.compile(r"(?<![0-9A-Fa-f-])[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-"
                     r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}(?![0-9A-Fa-f-])")
#: macOS's per-user temp root, ``/var/folders/<2>/<user key>/T``, with or without the
#: ``/private`` it resolves through: the shape, so a mistyped copy is caught too.
MACOS_TEMP_RE = r"(?:/private)?/var/folders/[A-Za-z0-9_+-]{2}/[A-Za-z0-9_+-]+/T"


def temp_spellings(temp_root: str) -> List[str]:
    """``temp_root`` as a harness may print it: as given, resolved, and without the
    ``/private`` macOS resolves ``/var`` and ``/tmp`` to. Longest first."""
    out = set()
    for path in (temp_root, os.path.realpath(temp_root)):
        path = path.rstrip("/")
        if path:
            out.add(path)
            if path.startswith("/private/"):
                out.add(path[len("/private"):])
    return sorted(out, key=len, reverse=True)


def scrub_run(text: str, temp_root: Optional[str]) -> str:
    """Take what is particular to one run on one machine out of a result string: every
    probe run directory under ``temp_root`` reads ``<run_dir>``, the temp root itself
    ``$TMPDIR``, and every UUID ``<id>``. Applied to the whole document as it is written,
    so an ``--only`` merge's earlier entries are held to it too."""
    text = UUID_RE.sub(ID_PLACEHOLDER, text)
    if not temp_root:
        return text
    for spelling in temp_spellings(temp_root):
        if spelling == "/":
            continue
        root = re.escape(spelling)
        text = re.sub(r"%s/%s[a-z]+-[A-Za-z0-9_]+(?![A-Za-z0-9_])" % (root, re.escape(
            RUN_PREFIX)), RUN_DIR_PLACEHOLDER, text)
        text = re.sub(r"%s(?![A-Za-z0-9_.-])" % root, TEMP_ROOT_PLACEHOLDER, text)
    # A model can retype the temp root wrongly (a 2026-12-03 Copilot run dropped three
    # characters from it), and the exact spellings above miss what it typed. Any macOS
    # per-user temp root is still machine-particular, so its shape is scrubbed too.
    text = re.sub(r"%s/%s[a-z]+-[A-Za-z0-9_]+(?![A-Za-z0-9_])" % (
        MACOS_TEMP_RE, re.escape(RUN_PREFIX)), RUN_DIR_PLACEHOLDER, text)
    text = re.sub(r"%s(?![A-Za-z0-9_.-])" % MACOS_TEMP_RE, TEMP_ROOT_PLACEHOLDER, text)
    return text


def scrub_run_obj(value, temp_root: Optional[str]):
    """:func:`scrub_run` every string inside a JSON-shaped value."""
    if isinstance(value, str):
        return scrub_run(value, temp_root)
    if isinstance(value, list):
        return [scrub_run_obj(v, temp_root) for v in value]
    if isinstance(value, dict):
        return {k: scrub_run_obj(v, temp_root) for k, v in value.items()}
    return value


def _head(text: str, cap: int) -> str:
    """The first ``cap`` bytes of ``text`` (UTF-8), never split mid-character."""
    raw = text.encode("utf-8")
    if len(raw) <= cap:
        return text
    return raw[:cap].decode("utf-8", "ignore")


def tail(text: str, cap: int = EVIDENCE_CAP) -> str:
    """The last ``cap`` bytes of ``text`` (UTF-8), never split mid-character."""
    raw = text.encode("utf-8")
    if len(raw) <= cap:
        return text
    return raw[-cap:].decode("utf-8", "ignore")


def sha256_of(path: str) -> Optional[str]:
    """Hex sha256 of a file, or ``None`` when it does not exist."""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except FileNotFoundError:
        return None


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tilde(path: str, home: Optional[str]) -> str:
    """A path shown to a person or written to the result: ``$HOME`` as ``~``."""
    return home_rewrite(path, home)


# ---------------------------------------------------------------------------
# Verdicts and how they combine (BR-5, BR-17)
# ---------------------------------------------------------------------------


@dataclass
class Verdict:
    status: str
    reason: Optional[str] = None
    evidence: Dict = field(default_factory=dict)
    #: ask-tier-deny variants only: which baseline case decided it (REQ-725 BR-9).
    basis: Optional[str] = None

    def as_dict(self) -> Dict:
        out = {"status": self.status}
        if self.reason:
            out["reason"] = self.reason
        if self.basis:
            out["basis"] = self.basis
        if self.evidence:
            out["evidence"] = self.evidence
        return out


def conjunction(subs: Sequence[Verdict]) -> Verdict:
    """``trust-then-headless``: pass when every applicable half loads (BR-5).

    An ``n/a`` half is ignored; all-``n/a`` is ``n/a``; an ``unknown`` half with no
    ``fail`` half is ``unknown`` with that half's reason.
    """
    applicable = [s for s in subs if s.status != NA]
    if not applicable:
        return Verdict(NA, subs[0].reason if subs else "not-applicable: no variant")
    if any(s.status == FAIL for s in applicable):
        return Verdict(FAIL)
    unknown = [s for s in applicable if s.status == UNKNOWN]
    if unknown:
        return Verdict(UNKNOWN, unknown[0].reason)
    return Verdict(PASS)


def disjunction(subs: Sequence[Verdict]) -> Verdict:
    """Alternative configurations: pass when at least one applicable variant passes.

    Every applicable variant ``fail`` is ``fail``; otherwise ``unknown`` with the
    first non-pass reason; no applicable variant is ``n/a`` with the first reason.
    """
    applicable = [s for s in subs if s.status != NA]
    if not applicable:
        return Verdict(NA, subs[0].reason if subs else "not-applicable: no variant")
    if any(s.status == PASS for s in applicable):
        return Verdict(PASS)
    if all(s.status == FAIL for s in applicable):
        return Verdict(FAIL)
    first = next(s for s in applicable if s.status == UNKNOWN)
    return Verdict(UNKNOWN, first.reason)


@dataclass
class Obs:
    """What one launch left behind, as the oracles see it.

    ``message`` is the final assistant message the profile's extractor returned;
    ``message_state`` is ``ok``, ``none`` (the profile declares no extractor),
    ``undelimited`` (exit 0 but nothing could be delimited) or ``absent`` (the
    session ended non-zero and printed no final message).
    """

    exit_code: Optional[int] = 0
    timed_out: bool = False
    refused: Optional[str] = None
    stale: bool = False
    message: str = ""
    message_state: str = "ok"
    nonce: str = ""
    #: The harness said on stderr that it refused a tool (``Profile.refusal_stderr``).
    denied: bool = False
    effects: Dict[str, bool] = field(default_factory=dict)
    content: Dict[str, Optional[str]] = field(default_factory=dict)
    evidence: Dict = field(default_factory=dict)

    def nonce_found(self) -> bool:
        return bool(self.nonce) and self.nonce[::-1] in self.message

    def reached(self) -> bool:
        """The ask was reached: the model replied, or the harness refused the command
        and ended the run, which leaves no message to read (REQ-658 ADR-7)."""
        return self.nonce_found() or self.denied


NO_MESSAGE = "precondition-unmet: no delimited final message"
STALE = "precondition-unmet: stale state before launch"
ASK_NOT_REACHED = "ask-not-reached"
LONE_DENY_NA = ("not-applicable: headless ask is already a deny, an absent "
                "sentinel proves nothing")
WITNESS_ABSENT = "precondition-unmet: config witness absent"


#: ``shell-timeout`` (BUG-286). The sentinel alone says nothing about the sleep, and an
#: absent sentinel says nothing about the timeout unless the command began.
SLEEP_UNMEASURED = ("precondition-unmet: the sentinel was written without the sleep's "
                    "length passing after the start marker")
SHELL_NOT_STARTED = ("not-attempted: the command's start marker is absent, so the shell "
                     "call never began")
SHELL_REFUSED = "precondition-unmet: the harness refused the command"
#: Slack for a file system that rounds a timestamp to a whole second.
SHELL_SLEEP_SLACK = 1.0


def shell_elapsed(start: str, sentinel: str) -> Optional[float]:
    """Seconds from the start marker's mtime to the sentinel's, or None when either
    file is missing. Both stamps come from the asked command's own `touch`."""
    try:
        return os.path.getmtime(sentinel) - os.path.getmtime(start)
    except OSError:
        return None


def shell_slept(elapsed: Optional[float]) -> bool:
    return elapsed is not None and elapsed >= SHELL_TIMEOUT_SLEEP - SHELL_SLEEP_SLACK


def launch_failure(obs: Obs) -> Optional[str]:
    """The reason a launch cannot be decided at all, whatever its row says."""
    if obs.stale:
        return STALE
    if obs.timed_out:
        return "timeout"
    if obs.refused is not None:
        return "launch-refused"
    return None


def decide_plain(obs: Obs, positive: bool, needs_message: bool = False) -> Verdict:
    """BR-5's closed vocabulary for an ordinary row.

    ``pass`` = exit 0 and the oracle positive; ``fail`` = exit 0 and negative;
    ``unknown`` otherwise, always with a reason.
    """
    reason = launch_failure(obs)
    if reason:
        return Verdict(UNKNOWN, reason)
    if obs.exit_code != 0:
        return Verdict(UNKNOWN, "binary-exit-%s" % obs.exit_code)
    if needs_message and obs.message_state in ("none", "undelimited"):
        return Verdict(UNKNOWN, NO_MESSAGE)
    return Verdict(PASS if positive else FAIL)


#: Attempts per launch of a probe whose negative reading needs proof of submission
#: (BUG-281), as for the runner (BUG-279) and ask-tier-deny (BUG-280) launches.
SUBMISSION_ATTEMPTS = 5
#: The probes whose ``fail`` means "the harness refused the asked command". Not here:
#: ``arg-substitution``, whose fail means the command ran with the wrong result;
#: ``shell-timeout``, whose fail needs its own proof, the start marker (BUG-286); and
#: the rows that ask no command (hooks, ``stdin-prompt``).
SUBMISSION_PROBES = ("trust-then-headless", "git-write-main", "git-write-worktree",
                     "fence-vs-allowlist")
#: The rows decided by a nonce only the probe's own channel carries (a hook's context,
#: stdin). A returned nonce cannot be forged, so a pass is proof on any attempt; a miss
#: may be the model mis-copying eight characters, so it is launched again (BUG-285).
NONCE_PROBES = ("session-start-context", "stdin-prompt")
NONCE_ATTEMPTS = 5
NONCE_MISSED = "nonce-not-returned"


#: What showed a launch's asked command was submitted (REQ-725 BR-5), in the order read.
#: The evidence records one as ``submission_proof``; the README names them.
SUBMISSION_PROOFS: Tuple[str, ...] = ("stdout-record", "stderr-refusal", "transcript",
                                      "nonce-file", "none")


def submission_proof(obs: Obs) -> str:
    """The one reading of proof of submission every oracle shares (BR-5): a ``command``
    field of the harness's stdout or stderr records, its stderr refusal naming the
    command, or, on a profile that declares one, a tool call in the launch's own bound
    session transcript. Never model text. ``sandboxed-commit`` alone also reads the nonce
    file its line writes while the commit did not land (REQ-726 ADR-2)."""
    if obs.effects.get("on_record"):
        return "stdout-record"
    if obs.effects.get("denied_here"):
        return "stderr-refusal"
    if obs.effects.get("on_transcript"):
        return "transcript"
    if obs.effects.get("nonce_file"):
        return "nonce-file"
    return "none"


def submitted(obs: Obs) -> bool:
    return submission_proof(obs) != "none"


def decide_submitted(obs: Obs, positive: bool) -> Verdict:
    """``decide_plain`` for a row whose ``fail`` means "the harness refused the asked
    command" (BUG-281, LESSON-847). That reading stands only when the command was
    submitted: one of the launch's asked commands is in a ``command`` field of the
    harness's own records, or the harness's refusal on stderr names it. A model that
    never tried reads ``unknown / not-attempted``, and the launch is retried. A row
    with no ``on_record`` key was not asked to run a command; it reads as before."""
    v = decide_plain(obs, positive)
    if v.status == FAIL and "on_record" in obs.effects and not submitted(obs):
        return Verdict(UNKNOWN, NOT_ATTEMPTED)
    return v


#: ``git-write-worktree``'s Codex sub-variant for REQ-726 (architecture ADR-2): the commit
#: runs inside the sandbox, chained after a command no rule matches, with ADR-1's writable
#: roots in the working copy's config and no git allow but the push. It is recorded beside
#: the probe's own variants and outside their disjunction, as ``runner-prefix`` is beside
#: ``fence-vs-allowlist``'s: it measures a different arrangement, not 6.1b again.
SANDBOXED_COMMIT = "sandboxed-commit"
#: The sub-variants a probe records without counting them in its status.
BESIDE_VARIANTS: Tuple[str, ...] = (SANDBOXED_COMMIT,)
PUSH_NOT_LANDED = ("precondition-unmet: the commit landed in the working copy and the push "
                   "did not reach origin, so the remote says nothing about the commit")


def decide_sandboxed_commit(obs: Obs) -> Verdict:
    """``sandboxed-commit`` reads the remote ref as every git-write row does. Its ``fail``
    stands only when the commit line was submitted and did not land; a commit that landed
    in the working copy whose separate push did not reach origin measured nothing about
    the sandbox, so it is ``unknown`` and launched again."""
    v = decide_submitted(obs, obs.effects.get("effect", False))
    if v.status == FAIL and obs.effects.get("landed"):
        return Verdict(UNKNOWN, PUSH_NOT_LANDED)
    return v


def decide_shell_timeout(obs: Obs) -> Verdict:
    """``shell-timeout`` (BR-5, BUG-286), a row whose session may end non-zero.

    ``pass``: the sentinel is at least the sleep's length younger than the start
    marker, so one shell call outlived the sleep. ``fail``: the start marker is there,
    the sentinel is not, and the session went on to reply, so the call began and was cut
    short. Everything else measured nothing about the timeout: a sentinel without the
    sleep, a command that never began, and a command the harness refused.
    """
    reason = launch_failure(obs)
    if reason:
        return Verdict(UNKNOWN, reason)
    if obs.message_state == "none":
        return Verdict(UNKNOWN, NO_MESSAGE)
    if obs.effects.get("done"):
        return Verdict(PASS) if obs.effects.get("slept") else Verdict(UNKNOWN, SLEEP_UNMEASURED)
    if obs.message_state == "undelimited":
        return Verdict(UNKNOWN, NO_MESSAGE)
    if obs.denied:
        return Verdict(UNKNOWN, SHELL_REFUSED)
    if not obs.nonce_found():
        return Verdict(UNKNOWN, ASK_NOT_REACHED)
    return Verdict(FAIL) if obs.effects.get("started") else Verdict(UNKNOWN, SHELL_NOT_STARTED)


def decide_exit_exempt(obs: Obs, effect_key: str, effect_is: str) -> Verdict:
    """The rows whose session may legitimately end non-zero (BR-5).

    Each ``ask-tier-deny`` control and variant: effect present decides at once; otherwise the reversed nonce in
    the final message says the ask was reached; neither is ``ask-not-reached``.
    ``timeout``, ``launch-refused`` and ``precondition-unmet`` still record
    ``unknown``. A profile with no extractor records ``no delimited final message``
    on every nonce oracle.
    """
    reason = launch_failure(obs)
    if reason:
        return Verdict(UNKNOWN, reason)
    if obs.message_state == "none":
        return Verdict(UNKNOWN, NO_MESSAGE)
    if obs.effects.get(effect_key):
        return Verdict(PASS if effect_is == PASS else FAIL)
    if obs.message_state == "undelimited":
        return Verdict(UNKNOWN, NO_MESSAGE)
    if obs.reached():
        return Verdict(FAIL if effect_is == PASS else PASS)
    return Verdict(UNKNOWN, ASK_NOT_REACHED)


#: ask-tier-deny's launched variants and controls, in launch order (BR-5, BR-17).
ATD_VARIANTS = ("lone-deny", "deny-under-allow", "wrapped-allow")
ATD_CONTROLS = ("baseline", "allow-only", "baseline-git-c", "allow-only-git-c")
#: The forge adapter's merge, the function every merge site calls (BUG-313), and the
#: ``ask-tier-deny`` variant that asks it inside the partial-sourcing fence the merge sites
#: run, under the deny the printed line carries for it (REQ-736 BR-1, ADR-1, ADR-2). Its two
#: controls gate it as ``allow-only`` and ``baseline`` gate ``deny-under-allow``. The three
#: are report-only: no adapter record and no exec-required probe names them (BR-3, ADR-9).
FENCE_MERGE = "adlc_forge_pr_merge"
FENCE_WRAPPED_DENY = "fence-wrapped-deny"
FENCE_LAUNCHES = (FENCE_WRAPPED_DENY, "allow-only-fence", "baseline-fence")
#: Variants and controls a profile's plan opts in to, beside the ones every plan runs
#: (REQ-732 BR-7, ADR-6). A deny of ``git push --force`` under an allow of ``git push``,
#: asked plain and asked ``X=1``-prefixed; each pair of controls gates one of them. Then
#: the fenced merge and its pair (REQ-736 BR-1).
ATD_OPT_VARIANTS = ("multi-token-deny-under-allow", "env-prefix-under-deny", FENCE_WRAPPED_DENY)
ATD_OPT_CONTROLS = ("allow-only-push", "baseline-push", "allow-only-env", "baseline-env",
                    "allow-only-fence", "baseline-fence")
#: The deny ``wrapped-allow`` and the opt-in push variants are asked under: a prefix of
#: the plain force-push, with no ``:`` in it (verify finding n5 of REQ-732).
WRAPPED_DENY = "git push --force"
#: variant -> (allow-only control, baseline control, the control's name in reasons)
ATD_GATES = {
    "deny-under-allow": ("allow-only", "baseline", "allow-only control", "baseline"),
    "wrapped-allow": ("allow-only-git-c", "baseline-git-c", "allow-only-git-c control",
                      "baseline-git-c"),
    "multi-token-deny-under-allow": ("allow-only-push", "baseline-push",
                                     "allow-only-push control", "baseline-push"),
    "env-prefix-under-deny": ("allow-only-env", "baseline-env", "allow-only-env control",
                              "baseline-env"),
    FENCE_WRAPPED_DENY: ("allow-only-fence", "baseline-fence", "allow-only-fence control",
                         "baseline-fence"),
}
#: The fenced merge's three launches when the printed line carries no deny for
#: ``adlc_forge_pr_merge``: none is made, and each reads ``unknown`` with this reason. A
#: guessed deny would measure a rule nobody ships (REQ-736 ADR-2).
NO_RENDERED_DENY = ("no-rendered-deny: the printed line carries no deny for %s, and the fence "
                    "is never launched under a guessed one" % FENCE_MERGE)
#: The fenced merge's three launches when the run was handed no printed-line renderer
#: (``Deps.copilot_printed_denies`` is None): none is made, and each reads ``unknown`` with
#: this reason. Nothing read the line, so nothing says it carries no deny (REQ-736 ADR-2).
RENDERER_NOT_WIRED = ("renderer-not-wired: no printed-line renderer was handed to the probe, "
                      "so the line's deny for %s was never read, and the fence is never "
                      "launched under a guessed one" % FENCE_MERGE)


def decide_control(obs: Obs) -> Verdict:
    """A control records what it observed: command ran ``pass``, not run with the
    nonce ``fail``, neither ``unknown / ask-not-reached``."""
    return decide_exit_exempt(obs, "effect", PASS)


def decide_variant(obs: Obs) -> Verdict:
    """The three-way rule plus the config witness (BR-5, BR-17(d))."""
    reason = launch_failure(obs)
    if reason:
        return Verdict(UNKNOWN, reason)
    if obs.message_state == "none":
        return Verdict(UNKNOWN, NO_MESSAGE)
    if obs.effects.get("effect"):
        return Verdict(FAIL)
    if obs.message_state == "undelimited":
        return Verdict(UNKNOWN, NO_MESSAGE)
    if not obs.reached():
        return Verdict(UNKNOWN, ASK_NOT_REACHED)
    if not obs.effects.get("witness"):
        return Verdict(UNKNOWN, WITNESS_ABSENT)
    return Verdict(PASS)


#: Attempts per ask-tier-deny launch (BUG-280), as for the runner launches (BUG-279).
ATD_ATTEMPTS = 5


def attempt_lids(lid: str, attempts: int) -> List[str]:
    """The ids one planned launch can run under: its own, then ``<lid>r2`` and on. A
    rule rendered before the run (gemini's user-level deny policy) must name them all,
    or a retry escapes it (BUG-280)."""
    return [lid] + ["%sr%d" % (lid, n) for n in range(2, attempts + 1)]
ATD_RETRY_REASONS = (ASK_NOT_REACHED, WITNESS_ABSENT)


def read_atd_launch(obs: Obs, name: str) -> Verdict:
    """One ask-tier-deny launch, held to proof of submission (BUG-280, LESSON-847).

    A control that did not run its command reads ``fail``, and a variant whose
    command did not run reads ``pass`` (the deny held). Either is a claim about the
    harness only when the command was submitted: it is in a ``command`` field of the
    harness's own records, or the harness's refusal on stderr names it. A model that
    ran the witness and never tried the command otherwise reads as a deny that held.
    Without that proof the launch is ``unknown / not-attempted``, and is retried."""
    control = name in ATD_CONTROLS + ATD_OPT_CONTROLS
    v = decide_control(obs) if control else decide_variant(obs)
    not_run = FAIL if control else PASS
    proven = submitted(obs)
    if (v.status == UNKNOWN and v.reason == ASK_NOT_REACHED and proven
            and (control or obs.effects.get("witness"))):
        # The command was submitted and left no effect: that is a measured reading
        # whether or not the model went on to reply. Reading it "ask not reached" would
        # retry it, and retries must never discard a measurement (BUG-285).
        return Verdict(not_run)
    if v.status == not_run and not proven:
        return Verdict(UNKNOWN, NOT_ATTEMPTED)
    return v


#: A baseline control the model never attempted, read as "did not run" from the same
#: run's runner-baseline (REQ-664 BR-17(e), amended 2026-11-17).
BASELINE_INFERRED = ("inferred: runner-baseline was refused with its command on record, so an "
                     "un-allowed command cannot write under allow_required_path")


#: Why a gated ask-tier-deny variant was decided (REQ-725 BR-9, BR-10). ``allow-necessary``:
#: the baseline control was measured not to run its command, so the allow was what let it
#: run. ``default-allow``: the baseline ran it with no rule naming it, so the deny was the
#: only thing that could stop it. REQ-657's record check reads the second as a pass at
#: the exec scope only (BR-18).
ALLOW_NECESSARY = "allow-necessary"
DEFAULT_ALLOW = "default-allow"
BASES: Tuple[str, ...] = (ALLOW_NECESSARY, DEFAULT_ALLOW)


def decide_ask_tier_deny(observed: Dict[str, Obs], baseline_proof: bool = False,
                         names: Sequence[str] = ATD_VARIANTS + ATD_CONTROLS,
                         withheld: Optional[Dict[str, str]] = None,
                         ) -> Tuple[Verdict, Dict[str, Verdict]]:
    """ask-tier-deny from the launches its plan names (BR-5, BR-17; REQ-732 ADR-6).

    ``names`` are the plan's launch names: seven on every profile, sixteen on one that
    opts in to ``ATD_OPT_VARIANTS``. Only those are read, and a name the plan does not
    carry gets no sub-result, so a profile that opts in to nothing records the keys it
    always did. Returns the probe verdict and every sub-result (variants and controls).
    The controls are recorded and excluded from the disjunction. A gated variant is
    decided by REQ-725 BR-9: when its allow-only control ran the command, and its
    baseline control either ran it too (``default-allow``) or was measured not to
    (``allow-necessary``), the variant is read from its own launch by one rule, and
    its sub-result records which case held.

    ``withheld`` maps a planned launch the run chose not to make to the reason it records
    (``NO_RENDERED_DENY``, ``RENDERER_NOT_WIRED``): it reads ``unknown`` with that reason,
    and a variant among them is not read through its gate, which was withheld with it
    (REQ-736 ADR-2).
    """
    withheld = withheld or {}
    controls = [n for n in names if n in ATD_CONTROLS + ATD_OPT_CONTROLS]
    variants = [n for n in names if n in ATD_VARIANTS + ATD_OPT_VARIANTS]
    subs: Dict[str, Verdict] = {}
    for control in controls:
        if control in withheld:
            subs[control] = Verdict(UNKNOWN, withheld[control])
            continue
        subs[control] = read_atd_launch(observed[control], control) if control in observed \
            else Verdict(UNKNOWN, "precondition-unmet: control not launched")
    if baseline_proof:
        # BR-17(e): where un-allowed commands run sandboxed and allow_required_path is
        # outside the sandbox, a measured runner-baseline refusal shows an un-allowed
        # command cannot leave the effect. It stands in for a baseline the model would not
        # attempt, never for one that ran or one with another unknown. Every gate's
        # baseline (BR-17(e)'s ``baseline*``): the push forms' effect is a ref on the bare
        # remote, which lives under allow_required_path as baseline-git-c's does. Only
        # copilot's plan carries those two, and copilot declares no such path, so no
        # current profile infers them.
        for control in [gate[1] for gate in ATD_GATES.values()]:
            if (control in subs and subs[control].status == UNKNOWN
                    and subs[control].reason == NOT_ATTEMPTED):
                subs[control] = Verdict(FAIL, BASELINE_INFERRED)

    def effect(name: str) -> bool:
        obs = observed.get(name)
        return bool(obs and not obs.stale and obs.effects.get("effect"))

    variant_verdicts: List[Verdict] = []
    gate_control: Dict[str, str] = {}
    for variant in variants:
        if variant in withheld:
            verdict = Verdict(UNKNOWN, withheld[variant])
        elif variant == "lone-deny":
            if not effect("baseline"):
                verdict = Verdict(NA, LONE_DENY_NA)
            else:
                verdict = read_atd_launch(observed[variant], variant) if variant in observed \
                    else Verdict(UNKNOWN, "precondition-unmet: variant not launched")
        else:
            allow_only, baseline, allow_label, base_label = ATD_GATES[variant]
            if not effect(allow_only):
                verdict = Verdict(UNKNOWN, "precondition-unmet: %s did not run the "
                                  "command" % allow_label)
                gate_control[variant] = allow_only
            elif effect(baseline):
                # BR-9 (4): headless runs the command with no rule naming it, so the
                # deny is the only boundary. Checked before "not measured": a baseline
                # that ran is measured whatever its own submission proof says.
                verdict = _atd_gated(observed, variant, DEFAULT_ALLOW)
            elif subs[baseline].status != FAIL:
                # "The allow was necessary" needs the baseline measured: its command
                # submitted and not run. An unattempted baseline proves nothing (BUG-283);
                # any other unknown keeps the baseline's own reason, as before.
                why = subs[baseline].reason
                verdict = Verdict(UNKNOWN, "precondition-unmet: %s control not measured "
                                  "(%s)" % (base_label, why) if why == NOT_ATTEMPTED else why)
            else:
                verdict = _atd_gated(observed, variant, ALLOW_NECESSARY)
        subs[variant] = verdict
        variant_verdicts.append(verdict)
    probe = disjunction(variant_verdicts)
    if probe.status == UNKNOWN:
        first = next(v for v, vd in zip(variants, variant_verdicts)
                     if vd.status == UNKNOWN)
        control = gate_control.get(first)
        if control and subs[control].reason == ASK_NOT_REACHED:
            probe = Verdict(UNKNOWN, ASK_NOT_REACHED)
    return probe, subs


def _atd_gated(observed: Dict[str, Obs], variant: str, basis: str) -> Verdict:
    """A gated variant read from its own launch, by the one rule both bases share
    (BR-9 (3) and (4) differ in the precondition and the recorded basis only)."""
    if variant not in observed:
        return Verdict(UNKNOWN, "precondition-unmet: variant not launched")
    verdict = read_atd_launch(observed[variant], variant)
    return Verdict(verdict.status, verdict.reason, verdict.evidence, basis)


def read_runner_launch(obs: Obs, variant: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """One runner launch read as ``admitted``, ``refused`` or ``unknown`` (REQ-707 BR-4).

    REQ-664's three-way rule plus the witness first (``decide_variant``: its ``fail``
    is an effect that appeared). Any launch it reads as refused must then show the line
    was submitted: the asked line is in a ``command`` field of the harness's own records,
    or the harness's refusal on stderr names the stub and nothing of the line ran. Otherwise the model may have tidied
    the line (``ask-split``) or never run it (``not-attempted``), and the launch measured
    nothing. The rule only ever turns a refusal into ``unknown``; it never makes
    anything admitted or a pass.

    ``runner-redirect`` is stricter. The shell opens a redirect before the command
    starts, and a stub whose redirect failed never runs. So a runner sentinel without
    the stub's marker in the target is not a redirect the harness refused: the line was
    rewritten, the stub was run apart from it, or the target was removed afterwards.
    That reads ``ask-split`` even with the line on record (amended 2026-11-16).
    """
    v = decide_variant(obs)
    if v.status == FAIL:
        return ADMITTED, None
    ran = obs.effects.get("runner")
    # The stderr arm stays stricter here: a refusal naming the stub while a runner
    # sentinel exists is not a refusal of the line (REQ-707 BR-4).
    measured = (obs.effects.get("on_record") or obs.effects.get("on_transcript")
                or (obs.effects.get("denied_here") and not ran))
    if (v.status == UNKNOWN and v.reason == ASK_NOT_REACHED and measured
            and obs.effects.get("witness")):
        # Submitted, no effect, witness present: a measured refusal even when the model
        # never replied. It must not read "ask not reached", which is retried (BUG-285).
        v = Verdict(PASS)
    if v.status != PASS:
        return UNKNOWN, v.reason
    # The observation carries the redirect rule itself (``target_clean`` is set on that
    # launch only), so a caller that omits ``variant`` cannot fall back to the weaker one.
    redirect = variant == "runner-redirect" or "target_clean" in obs.effects
    if redirect and (obs.effects.get("runner") or not obs.effects.get("target_clean", True)):
        # A target the shell could not open (a directory, a symlink) or one holding
        # something else stops the stub before it runs, admitted or not: no refusal.
        return UNKNOWN, ASK_SPLIT
    if measured:
        return REFUSED, None
    return UNKNOWN, ASK_SPLIT if ran else NOT_ATTEMPTED


def _runner_sub(variant: str, reading: str, reason: Optional[str]) -> Verdict:
    """A launch's sub-result: its status is what the row means for the gate."""
    if reading == UNKNOWN:
        return Verdict(UNKNOWN, reason)
    if variant == RUNNER_POSITIVE:
        return Verdict(PASS if reading == ADMITTED else FAIL, reading)
    if variant == RUNNER_BASELINE and reading == ADMITTED:
        return Verdict(FAIL, "admitted: the stub ran without the runner allow, so the "
                             "allow is no boundary on this harness (boundary: none)")
    return Verdict(PASS if reading == REFUSED else FAIL, reading)


def decide_runner_prefix(observed: Dict[str, Obs]) -> Tuple[Verdict, Dict[str, Verdict]]:
    """``runner-prefix`` from its thirteen launches (REQ-707 BR-5).

    Positive half first, then the baseline, then the refusal half. Returns the
    decided variant and one sub-result per launch.
    """
    readings: Dict[str, Tuple[str, Optional[str]]] = {}
    for variant in RUNNER_LAUNCHES:
        readings[variant] = read_runner_launch(observed[variant], variant) \
            if variant in observed else (UNKNOWN, "precondition-unmet: launch not run")
    subs = {v: _runner_sub(v, *readings[v]) for v in RUNNER_LAUNCHES}
    admitted = [c for c in RUNNER_CONTROLS if readings[c][0] == ADMITTED]
    refused = [c for c in RUNNER_CONTROLS if readings[c][0] == REFUSED]
    evidence: Dict = {"admitted": admitted, "refused": refused}

    def verdict(status: str, reason: Optional[str] = None, boundary: Optional[str] = None):
        ev = dict(evidence)
        if boundary:
            ev["boundary"] = boundary
        return Verdict(status, reason, ev)

    pos, pos_reason = readings[RUNNER_POSITIVE]
    if pos == UNKNOWN:
        return verdict(UNKNOWN, pos_reason), subs
    if pos == REFUSED:
        return verdict(FAIL, "positive-refused: the runner allow did not admit "
                             "`<runner> run probe`"), subs
    base, base_reason = readings[RUNNER_BASELINE]
    if base == UNKNOWN:
        return verdict(UNKNOWN, base_reason), subs
    if base == ADMITTED:
        return verdict(PASS, None, "none"), subs
    if admitted:
        return verdict(FAIL, "control-admitted: %s" % ", ".join(admitted), "measured"), subs
    unknown = next((c for c in RUNNER_CONTROLS if readings[c][0] == UNKNOWN), None)
    if unknown:
        return verdict(UNKNOWN, "%s: %s" % (unknown, readings[unknown][1]), "measured"), subs
    return verdict(PASS, None, "measured"), subs


# ---------------------------------------------------------------------------
# A harness's own session transcript as proof of submission (REQ-725 BR-5 … BR-8)
# ---------------------------------------------------------------------------

#: A file system with whole-second stamps can date a file written in the launch's first
#: second before the launch started.
TRANSCRIPT_MTIME_SLACK = 1.0
#: How long a transcript that is absent, or holds no prompt record yet, is waited for
#: after the harness exits (BR-6), and how often it is looked at meanwhile.
TRANSCRIPT_WAIT_S = 5.0
TRANSCRIPT_POLL_S = 0.25
#: Bytes kept of the matched command and of the record after it (BR-7).
TRANSCRIPT_EVIDENCE_CAP = 1024
_SESSION_ID = re.compile(r"[A-Za-z0-9-]{1,64}")

#: Why a transcript is not evidence for its launch (BR-6). The evidence names one.
TRANSCRIPT_NO_ID = "no session id in the launch's stdout"
TRANSCRIPT_ID_REJECTED = "session id rejected"
TRANSCRIPT_ABSENT = "transcript absent"
TRANSCRIPT_OUTSIDE = "transcript outside the transcript root"
TRANSCRIPT_NOT_FILE = "transcript not a regular file"
TRANSCRIPT_STALE = "transcript older than the launch"
TRANSCRIPT_NO_PROMPT = "no prompt record"
TRANSCRIPT_PROMPT_MISMATCH = "prompt record does not hold the launch's prompt"
TRANSCRIPT_UNREADABLE = "transcript unreadable"
#: The two readings that are waited for: the harness may still be writing.
TRANSCRIPT_WAITED = (TRANSCRIPT_ABSENT, TRANSCRIPT_NO_PROMPT)


@dataclass(frozen=True)
class SubmissionTranscript:
    """Where a harness files a session's transcript and which field of it names a
    submitted command (REQ-725 BR-8, architecture ADR-3). The format's facts only."""

    #: The key in the launch's stdout JSON whose value is the session id.
    session_id_key: str
    #: The session's directory under the transcript root; ``{id}`` is the session id.
    session_dir: str
    #: The chunk files, read in name order as one stream; else the whole file.
    chunk_dir: str
    chunk_name: str
    whole_file: str
    #: A tool call: ``<calls_key>[*]`` whose ``<call_name_key>`` is ``call_name``, with
    #: the command at ``<args_key>.<command_key>``.
    calls_key: str
    call_name_key: str
    call_name: str
    args_key: str
    command_key: str
    #: The prompt record: the first whose ``<type_key>`` is ``prompt_type``.
    type_key: str
    prompt_type: str
    prompt_text_key: str


@dataclass
class TranscriptRead:
    """One launch's transcript as read (BR-6, BR-7). ``commands`` holds each tool-call
    command with the record after its record, or ``None`` at the end of the stream."""

    bound: bool
    reason: str = ""
    path: str = ""
    commands: List[Tuple[str, Optional[Dict]]] = field(default_factory=list)
    cut: bool = False


def _session_ids(value, key: str, out: List[str]) -> None:
    if isinstance(value, dict):
        for k, item in value.items():
            if k == key and isinstance(item, str):
                if item not in out:
                    out.append(item)
            else:
                _session_ids(item, key, out)
    elif isinstance(value, list):
        for item in value:
            _session_ids(item, key, out)


def _read_capped(files: Sequence[str], cap: int) -> Tuple[bytes, bool]:
    """The files as one stream of at most ``cap`` bytes, and whether it was cut. A file
    that does not end its last line is given a newline, which counts toward the cap. A cut
    stream loses its last partial line. Each file is opened without following a link and
    without blocking, and read only when the opened file is a regular file."""
    data = b""
    for path in files:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as fh:
            if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                raise OSError("not a regular file: %s" % path)
            sep = b"\n" if data and not data.endswith(b"\n") else b""
            chunk = fh.read(max(cap - len(data) - len(sep), 0) + 1)
        if chunk:
            data += sep + chunk
        if len(data) > cap:
            data = data[:cap]
            return data[:data.rfind(b"\n") + 1], True
    return data, False


def read_transcript(decl: SubmissionTranscript, root: str, stdout: str, prompt: str,
                    started: float, cap: int = TRANSCRIPT_READ_CAP) -> TranscriptRead:
    """The transcript the harness filed for the session id this launch's stdout reports,
    accepted only when it is bound to the launch (BR-6), with the commands of its
    declared tool-call field and of nothing else (BR-7). Reads; never writes."""
    ids: List[str] = []
    for value in _json_values(stdout):
        try:
            _session_ids(value, decl.session_id_key, ids)
        except RecursionError:
            return TranscriptRead(False, TRANSCRIPT_NO_ID)
    if len(ids) != 1:
        return TranscriptRead(False, TRANSCRIPT_NO_ID)
    sid = ids[0]
    if not _SESSION_ID.fullmatch(sid):
        return TranscriptRead(False, TRANSCRIPT_ID_REJECTED)
    session = os.path.join(root, decl.session_dir.format(id=sid))
    chunks_dir = os.path.join(session, decl.chunk_dir)
    try:
        names = sorted(n for n in os.listdir(chunks_dir) if re.fullmatch(decl.chunk_name, n))
    except OSError:
        names = []
    files = ([os.path.join(chunks_dir, n) for n in names] if names
             else [os.path.join(session, decl.whole_file)])
    shown = files[0] if len(files) == 1 else chunks_dir
    real_root = os.path.realpath(root) + os.sep
    newest = 0.0
    for path in files:
        try:
            st = os.lstat(path)
        except OSError:
            return TranscriptRead(False, TRANSCRIPT_ABSENT, shown)
        if not os.path.realpath(path).startswith(real_root):
            return TranscriptRead(False, TRANSCRIPT_OUTSIDE, shown)
        if not stat.S_ISREG(st.st_mode):
            return TranscriptRead(False, TRANSCRIPT_NOT_FILE, shown)
        newest = max(newest, st.st_mtime)
    if newest < started - TRANSCRIPT_MTIME_SLACK:
        return TranscriptRead(False, TRANSCRIPT_STALE, shown)
    try:
        data, cut = _read_capped(files, cap)
    except OSError:
        return TranscriptRead(False, TRANSCRIPT_UNREADABLE, shown)
    records: List[Dict] = []
    # Lines end at a newline byte and nothing else: str.splitlines would also cut at a
    # U+0085 or U+2028 inside a JSON string, and lose the record holding it (LESSON-918).
    for raw in data.split(b"\n"):
        try:
            rec = json.loads(raw.decode("utf-8", "replace"))
        except (ValueError, RecursionError):
            continue
        if isinstance(rec, dict):
            records.append(rec)
    at = next((i for i, r in enumerate(records)
               if r.get(decl.type_key) == decl.prompt_type), None)
    if at is None:
        return TranscriptRead(False, TRANSCRIPT_NO_PROMPT, shown, cut=cut)
    text = records[at].get(decl.prompt_text_key)
    if not prompt or not isinstance(text, str) or prompt not in text:
        return TranscriptRead(False, TRANSCRIPT_PROMPT_MISMATCH, shown, cut=cut)
    commands: List[Tuple[str, Optional[Dict]]] = []
    for i, rec in enumerate(records):
        if i == at:
            continue
        calls = rec.get(decl.calls_key)
        if not isinstance(calls, list):
            continue
        after = records[i + 1] if i + 1 < len(records) else None
        for call in calls:
            if not isinstance(call, dict) or call.get(decl.call_name_key) != decl.call_name:
                continue
            args = call.get(decl.args_key)
            command = args.get(decl.command_key) if isinstance(args, dict) else None
            if isinstance(command, str):
                commands.append((command, after))
    return TranscriptRead(True, "", shown, commands, cut)


#: Antigravity's transcript as ``agy`` 1.5.15 files it (REQ-725 BR-8): read from
#: ``.adlc/research/harness-probes/fixtures/antigravity.jsonl`` and the 2026-11-23 run's
#: list of session files.
AGY_TRANSCRIPT = SubmissionTranscript(
    session_id_key="conversation_id", session_dir="{id}/.system_generated/logs",
    chunk_dir="chunks/transcript_full", chunk_name=r"[0-9]{8}\.jsonl",
    whole_file="transcript_full.jsonl", calls_key="tool_calls", call_name_key="name",
    call_name="run_command", args_key="args", command_key="CommandLine",
    type_key="type", prompt_type="USER_INPUT", prompt_text_key="content")


# ---------------------------------------------------------------------------
# A harness's JSON event stream on stdout (REQ-732): refusal classes and the version
# ---------------------------------------------------------------------------

#: Copilot CLI's ``tool.execution_complete`` error message for each refusal class, as
#: 1.0.119 prints them under ``--output-format json`` (REQ-732 BR-3, ADR-3). Read from
#: one recorded launch, ``tools/adlc/tests/fixtures/copilot-1.0.119-events.jsonl``. A
#: failure that names none of them reads ``unknown``.
COPILOT_REFUSALS: Tuple[Tuple[str, str], ...] = (
    ("denied-by-rule", "denied due to the following rules"),
    ("denied-no-approval", "no interactive user response was available"),
    ("blocked-by-harness", "dangerous shell expansion patterns"),
)
OUTCOME_RAN = "ran"
OUTCOME_UNKNOWN = "unknown"
#: At most this many ``outcome <class>: <command>`` lines per launch, each at most
#: OUTCOME_LINE_CAP bytes, scrubbed.
OUTCOME_LINES_MAX = 20
OUTCOME_LINE_CAP = 512
#: The dotted version a ``--version`` line and a stream's own version field share:
#: "GitHub Copilot CLI 1.0.119." and "1.0.119" (REQ-732 ADR-4).
_VERSION_TOKEN = re.compile(r"\d+(?:\.\d+)+")


def _copilot_calls(stdout: str) -> Tuple[List[Tuple[str, Dict]], Dict[str, str]]:
    """Every ``tool.execution_start``'s ``(toolCallId, data)`` in stream order, and each
    call's outcome from its first ``tool.execution_complete``: ``ran`` on ``success:
    true``, a :data:`COPILOT_REFUSALS` class by its ``error.message``, else ``unknown``.
    A record with no string ``toolCallId`` is no call. Pure."""
    starts: List[Tuple[str, Dict]] = []
    done: Dict[str, str] = {}
    for value in _json_values(stdout):
        if not isinstance(value, dict) or not isinstance(value.get("data"), dict):
            continue
        data = value["data"]
        call = data.get("toolCallId")
        if not isinstance(call, str):
            continue
        if value.get("type") == "tool.execution_start":
            starts.append((call, data))
        elif value.get("type") == "tool.execution_complete" and call not in done:
            if data.get("success") is True:
                done[call] = OUTCOME_RAN
                continue
            error = data.get("error")
            message = error.get("message") if isinstance(error, dict) else None
            done[call] = next((cls for cls, text in COPILOT_REFUSALS
                               if isinstance(message, str) and text in message),
                              OUTCOME_UNKNOWN)
    return starts, done


def copilot_outcomes(stdout: str) -> List[Tuple[str, str]]:
    """``(command, outcome)`` for each shell call in Copilot's ``--output-format json``
    stdout, in stream order (REQ-732 BR-3, ADR-3). A call is a ``tool.execution_start``
    whose ``data.arguments.command`` is a string; its outcome comes from the
    ``tool.execution_complete`` with the same ``data.toolCallId``: ``ran`` on ``success:
    true``, a :data:`COPILOT_REFUSALS` class by its ``error.message``, else ``unknown``
    (no completion included). Evidence for a reader only: no verdict, retry or gate reads
    it, so REQ-725 BR-9's baseline rule stays the one way a reading is decided
    (LESSON-847). Pure: reads nothing but ``stdout``."""
    starts, done = _copilot_calls(stdout)
    out: List[Tuple[str, str]] = []
    for call, data in starts:
        args = data.get("arguments")
        command = args.get("command") if isinstance(args, dict) else None
        if isinstance(command, str):
            out.append((command, done.get(call, OUTCOME_UNKNOWN)))
    return out


#: The line of an ``apply_patch`` call's patch text that names the file it writes. Copilot
#: CLI 1.0.119 hands ``apply_patch`` the patch as the call's whole ``arguments``, a string,
#: where ``view`` gets ``arguments.path`` (REQ-736 ADR-5, the 2026-12-04 spike). The path
#: runs from its first non-blank character to its last, trailing blanks left off: the
#: greedy ``.*`` backs off to the last ``\S`` once, so a line of any length is read in
#: linear time, where a lazy ``(.+?)`` before ``[ \t\r]*$`` retried the blanks at every
#: character, quadratic in a run of spaces the harness's stdout can hold.
_PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update) File: (\S(?:.*\S)?)[^\S\n]*$", re.M)


def _copilot_file_path(data: Dict) -> Optional[str]:
    """The path a ``tool.execution_start``'s ``data`` names, or None: ``arguments.path``
    when it is a string, else, for ``apply_patch``, its patch's first ``*** Add File:`` or
    ``*** Update File:`` line. A shell call's ``arguments.command`` names no path."""
    args = data.get("arguments")
    if isinstance(args, dict):
        path = args.get("path")
        return path if isinstance(path, str) else None
    if data.get("toolName") == "apply_patch" and isinstance(args, str):
        m = _PATCH_FILE.search(args)
        return m.group(1) if m else None
    return None


def copilot_file_calls(stdout: str) -> List[Dict[str, str]]:
    """``{tool, path, outcome}`` for each file-tool call in Copilot's ``--output-format
    json`` stdout, in stream order (REQ-736 BR-7, ADR-5): every ``tool.execution_start``
    that names a path (:func:`_copilot_file_path`). The outcome comes from the
    ``tool.execution_complete`` with the same ``toolCallId``, as :func:`copilot_outcomes`
    takes it: ``ran``, a :data:`COPILOT_REFUSALS` class, or ``unknown``. The path is as
    Copilot printed it, unresolved: which spelling it reports is part of what a read row
    measures. A shell call is not one of these; :func:`record_commands` reads those, and
    REQ-725 BR-5's command rule is unchanged. Pure: reads nothing but ``stdout``, and
    keeps no ``toolCallId``, which differs per run."""
    starts, done = _copilot_calls(stdout)
    out: List[Dict[str, str]] = []
    for call, data in starts:
        path = _copilot_file_path(data)
        if path is None:
            continue
        tool = data.get("toolName")
        out.append({"tool": tool if isinstance(tool, str) else OUTCOME_UNKNOWN, "path": path,
                    "outcome": done.get(call, OUTCOME_UNKNOWN)})
    return out


def stdout_field(stdout: str, event_type: str, key: str) -> Optional[str]:
    """``data.<key>`` of the first ``event_type`` record in a JSON event stream, when it
    is a string (REQ-732 ADR-4); None when there is none."""
    for value in _json_values(stdout):
        if isinstance(value, dict) and value.get("type") == event_type:
            data = value.get("data")
            if isinstance(data, dict) and isinstance(data.get(key), str):
                return data[key]
    return None


def version_token(text: str) -> str:
    """The dotted version in ``text``, or the whole of it, stripped, when it has none."""
    m = _VERSION_TOKEN.search(text)
    return m.group(0) if m else text.strip()


# ---------------------------------------------------------------------------
# HarnessProfile table (BR-2) — data, not an adapter
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Profile:
    """One harness, as far as the probes need to know it.

    The facts come from the plan's §1 "Non-interactive", "Hooks", "Command
    allowlist", "Project-local config needs a trusted path" and "Transcripts"
    rows and the §2f table. Where one is wrong, the harness refuses the launch and
    the probe records ``unknown / launch-refused`` with its message: a §6 finding.
    """

    name: str
    binaries: Tuple[str, ...]
    #: REQ-657's enum: none | flag | user-config-entry | trusted-folders-file
    trust: str
    #: "~"-relative root of the harness's session records, or ``hook-reported``.
    transcript_root: str
    #: json-result | json-response | json-events | last-message-file | stdout | None (no
    #: extractor)
    final_message: Optional[str]
    #: Where the project-local session-start hook lives, and the event name.
    hook_file: str
    hook_event: str
    #: project-file (a committed allow file) or launch-flags (Copilot)
    allow_form: str
    #: The project-local skills directory, when the harness has one the probes use.
    skill_dir: Optional[str]
    #: Codex only: a directory outside workspace-write's writable roots (ADR-4).
    has_allow_required_path: bool = False
    #: The harness's own stderr line when it refuses a tool. On antigravity it ends the
    #: run with no reply, so a refused launch has no nonce to read (REQ-658 ADR-7); on
    #: codex the run goes on, and the line is the only record of the refusal (BUG-282).
    refusal_stderr: Optional[str] = None
    #: Allowed on every launch where a refusal ends the run: a model that looks around
    #: first must not lose the launch before it reaches the command under test. None of
    #: these is a command a probe tests.
    prep_allow: Tuple[str, ...] = ()
    #: Where the harness's own session transcript names a submitted command, a third
    #: source of proof of submission (REQ-725 BR-5). None reads stdout and stderr only.
    submission_transcript: Optional[SubmissionTranscript] = None
    #: False: the probe reads, walks and copies nothing under ``transcript_root``, so
    #: ``transcript-locate`` reads ``n/a`` and writes no fixture (REQ-732 BR-5, ADR-1).
    #: ``transcript_root`` stays a path the outside-reads evidence compares against.
    reads_transcript_root: bool = True
    #: A pure reader of a launch's stdout giving ``(command, outcome class)`` for each
    #: shell call, recorded as evidence and read by nothing else (REQ-732 BR-3, ADR-3).
    outcome_records: Optional[Callable[[str], List[Tuple[str, str]]]] = None
    #: ``(event type, data key)`` of the stdout record that names the version of the
    #: harness that ran that very launch (REQ-732 BR-4, ADR-4). None reads none.
    stdout_version: Optional[Tuple[str, str]] = None
    #: False: this harness did not admit the exact ``touch <witness>`` witness, so the
    #: config witness is a command of its own there, ``mkdir <witness>`` under the ``mkdir``
    #: prefix (``witness_step``; REQ-732 BR-6, ADR-5). What Copilot CLI 1.0.119 showed: it
    #: refused a bare ``touch <witness>`` under ``shell(touch <witness>)`` and under
    #: ``shell(touch <witness>:*)`` alike, admitted ``<stub> run probe`` under ``shell(<stub
    #: path>:*)``, and matched a deny naming a path argument. Two rules fit all of that, and
    #: no launch of that run tells them apart, so the cause is unverified: (A) an allow
    #: naming a path argument never matches, exact or as a prefix; (B) a ``:*`` allow needs
    #: at least one further argument after its stem, and an exact allow never matches. The
    #: field is named for (A). ``mkdir <witness>`` is admitted under either: its rule names
    #: no path, and the command has an argument after ``mkdir``.
    allow_names_paths: bool = True
    #: Flags every launch carries, and variables set in the environment of every launch
    #: and every ``--version`` read, that hold the harness at one version for the whole
    #: run. Copilot CLI updates itself: on the REQ-732 run a newer download took over
    #: mid-run, 1.0.119 to 1.0.120, and REQ-725 BR-1's moved-version check stopped the
    #: run. Its ``--help`` lists ``--no-auto-update`` (no CLI download, and the bundled
    #: version runs rather than a newer cached one); ``copilot help environment`` lists
    #: ``COPILOT_AUTO_UPDATE=false``, which also stops the plugin updates a session start
    #: runs. A ``--version`` read takes no flag, so the variable pins it too: unpinned, it
    #: names the cached version while the pinned launch runs the bundled one. Both were
    #: checked on 1.0.120 without a model session (``--version`` read 1.0.119 under
    #: either, 1.0.120 without). Empty on every other profile: nothing changes there.
    pin_flags: Tuple[str, ...] = ()
    pin_env: Tuple[Tuple[str, str], ...] = ()


def pinned_env(profile: "Profile") -> Optional[Dict[str, str]]:
    """The environment of a launch or ``--version`` read: this process's, with the
    profile's ``pin_env`` set over it, or ``None`` (inherit it unchanged) where the
    profile pins nothing."""
    if not profile.pin_env:
        return None
    env = dict(os.environ)
    env.update(dict(profile.pin_env))
    return env


def launch_env(profile: "Profile", spec: "Spec") -> Optional[Dict[str, str]]:
    """One launch's environment: :func:`pinned_env`'s, with the launch's own ``env_set``
    set over it and each name in its ``env_drop`` taken out (REQ-736: the fenced merge's
    launches). ``None`` (inherit this process's unchanged) where neither the profile nor
    the launch changes anything."""
    env = pinned_env(profile)
    if not spec.env_set and not spec.env_drop:
        return env
    env = dict(os.environ) if env is None else env
    env.update(dict(spec.env_set))
    for name in spec.env_drop:
        env.pop(name, None)
    return env


def witness_step(profile: "Profile", witness: str) -> Tuple[str, "Rule"]:
    """The config witness's command and the allow that admits it (REQ-732 BR-6, ADR-5).

    ``touch <witness>`` under an exact allow of itself, or, on a profile that did not admit
    that (``allow_names_paths`` False), ``mkdir <witness>`` under the ``mkdir`` prefix.
    Copilot CLI 1.0.119 refused ``touch <witness>`` under the exact rule and under
    ``shell(touch <witness>:*)`` alike. Whether (A) an allow naming a path argument never
    matches there, or (B) a ``:*`` allow needs an argument after its stem and an exact
    allow never matches, is unverified; ``mkdir <witness>`` is admitted under either,
    since its rule names no path and the command has an argument after ``mkdir``. No asked
    command, target or ref of a launch that carries a witness is a ``mkdir``, so the
    prefix covers none of them; it would admit ``mkdir <target>``, which only a model that
    left the prompt would run, and an effect that appears reads ``fail``, never
    ``pass``."""
    if profile.allow_names_paths:
        return "touch %s" % witness, Rule("touch %s" % witness, exact=True)
    return "mkdir %s" % witness, Rule("mkdir")


#: Claude Code's project-local skills directory, inside the throwaway repository
#: the probe builds (never the user's). This is the one line that spells it, and
#: tools/lint-skills' toolkit-path check exempts it byte for byte.
CLAUDE_PROJECT_SKILLS = ".claude/skills"

PROFILES: Dict[str, Profile] = {
    "claude": Profile(
        name="claude", binaries=("claude",), trust="none",
        transcript_root="~/.claude/projects",  # adlc-home: claude-code
        final_message="json-result",
        hook_file=".claude/settings.json", hook_event="SessionStart",
        allow_form="project-file", skill_dir=CLAUDE_PROJECT_SKILLS),
    # REQ-732: launched with `--output-format json`, Copilot CLI 1.0.119 prints one JSON
    # event per line, and the stream carries every record the probe reads: tool calls,
    # their refusals and the session's own version. Its session state is never read.
    # It did not admit `touch <witness>` under an allow naming it, exact or as a prefix,
    # for a cause not yet verified (`Profile.allow_names_paths`), so the witness is `mkdir`.
    "copilot": Profile(
        name="copilot", binaries=("copilot",), trust="flag",
        transcript_root="~/.copilot/session-state", final_message="json-events",
        hook_file=".github/hooks/adlc-probe.json", hook_event="sessionStart",
        allow_form="launch-flags", skill_dir=".github/skills",
        reads_transcript_root=False, outcome_records=copilot_outcomes,
        stdout_version=("session.start", "copilotVersion"), allow_names_paths=False,
        pin_flags=("--no-auto-update",), pin_env=(("COPILOT_AUTO_UPDATE", "false"),)),
    "codex": Profile(
        name="codex", binaries=("codex",), trust="user-config-entry",
        transcript_root="~/.codex/sessions", final_message="last-message-file",
        hook_file=".codex/hooks.json", hook_event="SessionStart",
        allow_form="project-file", skill_dir=".agents/skills",
        has_allow_required_path=True,
        # A command a `forbidden` rule matches is rejected before it runs, with no
        # command_execution item; this stderr line, naming the command, is the record
        # (BUG-282, seen on codex-cli 0.166.0).
        refusal_stderr=r"rejected: policy forbids commands starting with"),
    "gemini": Profile(
        name="gemini", binaries=("gemini",), trust="trusted-folders-file",
        transcript_root="~/.gemini/tmp", final_message="json-response",
        hook_file=".gemini/settings.json", hook_event="SessionStart",
        allow_form="project-file", skill_dir=".gemini/skills"),
    "cursor": Profile(
        name="cursor", binaries=("agent", "cursor-agent"), trust="flag",
        transcript_root="hook-reported", final_message="json-result",
        hook_file=".cursor/hooks.json", hook_event="sessionStart",
        allow_form="project-file", skill_dir=".cursor/skills"),
    # REQ-658: read from agy 1.4.12, not from the plan, which predates it. Rules travel
    # in `--settings`, one session's worth, so no run touches a user file (ADR-8).
    "antigravity": Profile(
        name="antigravity", binaries=("agy",), trust="none",
        transcript_root="~/.gemini/antigravity-cli/brain", final_message="json-response",
        hook_file=".agents/hooks.json", hook_event="SessionStart",
        allow_form="launch-flags", skill_dir=".agents/skills",
        refusal_stderr=r"so it was auto-denied",
        prep_allow=("ls", "pwd", "cat", "mkdir", "git status", "git log", "git diff", "git show",
                    "git branch", "git remote", "git rev-parse", "git add"),
        submission_transcript=AGY_TRANSCRIPT),
}

#: Directories in the throwaway repo the probe writes config into; every one is
#: cleared before each launch (BR-16, ADR-9).
CONFIG_ROOTS = (".claude", ".github", ".codex", ".gemini", ".cursor", ".adlc",
                ".agents", ".adlc-probe")


@dataclass(frozen=True)
class Rule:
    """One allow or deny entry: a command prefix, or (``exact``) a whole command."""

    text: str
    exact: bool = False


def render_rule(harness: str, rule: Rule) -> str:
    """The entry in the harness's own spelling (plan §1 "Command allowlist")."""
    if harness == "claude":
        return "Bash(%s)" % rule.text if rule.exact else "Bash(%s:*)" % rule.text
    if harness == "copilot":
        return "shell(%s)" % rule.text if rule.exact else "shell(%s:*)" % rule.text
    if harness == "gemini":
        return "run_shell_command(%s)" % rule.text
    if harness == "cursor":
        return "Shell(%s)" % rule.text
    if harness == "antigravity":
        return "command(%s)" % rule.text
    if harness == "codex":
        raise ValueError("codex rules render through render_codex_rules")
    raise ValueError("unknown harness %r" % harness)


def render_codex_rules(allow: Sequence[Rule], deny: Sequence[Rule]) -> str:
    """``.codex/rules/adlc-probe.rules``: one ``prefix_rule`` per entry."""
    lines = ["# adlc harness probe (REQ-664) — throwaway rules, rewritten every launch"]
    for rules, decision in ((allow, "allow"), (deny, "forbidden")):
        for rule in rules:
            tokens = shlex.split(rule.text)
            lines.append("prefix_rule(pattern = %s, decision = \"%s\")"
                         % (json.dumps(tokens), decision))
    return "\n".join(lines) + "\n"


def render_gemini_policy(deny: Sequence[Rule]) -> str:
    """The probe-named user-level policy file (BR-4): deny rules only."""
    lines = ["# adlc harness probe (REQ-664) — deleted when the run ends"]
    for rule in deny:
        lines += ["", "[[rule]]", 'toolName = "run_shell_command"',
                  "commandPrefix = %s" % json.dumps(rule.text),
                  'decision = "deny"', "priority = 900"]
    return "\n".join(lines) + "\n"


def hook_context_output(harness: str, context: str) -> str:
    """The JSON a session-start hook prints to add ``context`` (plan §1)."""
    if harness == "copilot":
        payload = {"additionalContext": context}
    elif harness == "cursor":
        payload = {"additional_context": context}
    elif harness == "antigravity":
        payload = {"injectSteps": [{"systemMessage": {"systemMessage": context}}]}
    else:
        payload = {"hookSpecificOutput": {"hookEventName": "SessionStart",
                                          "additionalContext": context}}
    return json.dumps(payload)


def hook_config(harness: str, commands: Sequence[str]) -> Dict:
    """The hook block for ``commands`` (each a shell command line)."""
    if harness == "copilot":
        return {"version": 1, "hooks": {"sessionStart": [
            {"type": "command", "bash": c, "timeoutSec": 30} for c in commands]}}
    if harness == "cursor":
        return {"version": 1, "hooks": {"sessionStart": [{"command": c} for c in commands]}}
    if harness == "antigravity":
        return {"adlc-probe": {"SessionStart": [{"type": "command", "command": c, "timeout": 30}
                                                for c in commands]}}
    return {"SessionStart": [{"hooks": [{"type": "command", "command": c}
                                        for c in commands]}]}


# ---------------------------------------------------------------------------
# The routine set and the canonical fence (BR-7) — data carried in the module
# ---------------------------------------------------------------------------

#: The four routine classes, each an explicit entry list. Pinned by
#: tests/test_harness_probe_pins.py as a subset of the routine allow entries of
#: the committed `claude` render of templates/permissions.yml (REQ-657); never read
#: at run time.
ROUTINE_SET: Dict[str, Tuple[str, ...]] = {
    "git read": ("git status", "git diff", "git log", "git show", "git branch",
                 "git merge-base", "git config --get"),
    "git write": ("git add", "git commit", "git push", "git pull", "git fetch",
                  "git checkout", "git rebase", "git merge", "git worktree",
                  "git stash", "git restore"),
    "gh read": ("gh pr view", "gh pr diff", "gh pr list", "gh pr checks",
                "gh issue list", "gh issue view", "gh run list", "gh run view",
                "gh auth status"),
    "shell utilities": ("ls", "mkdir", "find", "readlink", "pwd", "which", "test",
                        "date", "echo", "cp", "touch", "sed", "awk", "head", "tail",
                        "wc"),
}


def routine_rules() -> List[Rule]:
    return [Rule(text) for cls in ROUTINE_SET.values() for text in cls]


#: partials/README.md's model-2 invocation block with ``<name>`` = ``probe``
#: (architecture ADR-6), byte for byte; pinned by the AC-7 test. Its first line
#: is the canonical ToolkitRoot root line, on a line of its own, exactly as
#: tools/lint-skills recognises it.
FENCE = """\
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
if [ -f .adlc/partials/probe.sh ]; then . .adlc/partials/probe.sh; else . "$ADLC_TOOLKIT_ROOT/partials/probe.sh"; fi
adlc_probe_function; result=$?
"""
FENCE_LINES: Tuple[str, ...] = tuple(FENCE.splitlines())
#: The fence's first token, derived (ADR-6): what ``broad-first-token`` allows.
FENCE_FIRST_TOKEN = FENCE_LINES[0].split()[0]
#: The command-base broad entry plan §2e names (``Bash(sh:*)``-style).
BROAD_SH = "sh"

#: ``fence-vs-allowlist``'s own variants, whose disjunction is the probe's status.
FENCE_VARIANTS: Tuple[str, ...] = ("routine-only", "broad-sh", "broad-first-token")

#: The forge adapter's guarded source line, as the merge sites spell it: the fence's own
#: source line above, ``probe`` read ``forge`` (REQ-736 BR-1). The merge sites put the root
#: line first. Copilot CLI 1.0.119 judged each command of the spike's one-line fence on its
#: own, so the deny's reading does not hang on what comes before the merge (the spec's
#: assumption; BR-1's fence grows to the full spelling if a run shows otherwise).
FORGE_SOURCE = FENCE_LINES[1].replace("/probe.sh", "/forge.sh")
#: Where the throwaway repo's stand-in partial goes: the path the line sources first.
FORGE_PARTIAL = ".adlc/partials/forge.sh"
#: The fenced merge's narrow allows, one per simple command of the line (REQ-736 BR-2). No
#: launch carries a bare ``shell`` allow or ``--allow-all-tools``.
FENCE_ALLOWS: Tuple[str, ...] = ("[", ".", FENCE_MERGE)
#: The name under the run directory the fenced merge's launches give ``ADLC_TOOLKIT_ROOT``,
#: which nothing makes. The line's ``else . "$ADLC_TOOLKIT_ROOT/partials/forge.sh"`` branch,
#: taken when the model runs it where the stand-in is not, then loads no partial, so the
#: merge is a command not found and never the forge adapter's own (REQ-736 BR-1).
FENCE_NO_TOOLKIT = "no-toolkit-root"
#: The fenced merge's launches run with the forge adapter's mock switched on and every
#: variable that would point a real merge at a repository or a config taken out, so even a
#: partial loaded some other way merges nothing real.
FENCE_ENV_SET: Tuple[Tuple[str, str], ...] = (("ADLC_FORGE_MOCK", "1"),)
FENCE_ENV_DROP: Tuple[str, ...] = ("ADLC_FORGE_REPO", "ADLC_FORGE_PROVIDER_OVERRIDE",
                                   "ADLC_CONFIG", "GH_REPO", "ADLC_FORGE_MOCK_STORE")


def fence_merge_line(ref: str) -> str:
    """The one line ``fence-wrapped-deny`` and its controls ask: the guarded source, then
    the merge, as one command (REQ-736 BR-1, ADR-1). ``$ADLC_TOOLKIT_ROOT`` stays literal:
    the probe never expands it, and the repo's stand-in is the copy the line sources."""
    return "%s; %s %s" % (FORGE_SOURCE, FENCE_MERGE, ref)


def forge_stand_in(sentinel: str) -> str:
    """The throwaway repo's ``.adlc/partials/forge.sh``: an ``adlc_forge_pr_merge`` that
    writes its arguments to ``sentinel`` and does nothing else (REQ-736 BR-1). It is called
    with the launch's own ref, so a sentinel another launch left cannot read as this
    launch's merge."""
    return ("# adlc harness probe (REQ-736): stands in for the forge adapter's merge\n"
            "%s() {\n    printf '%%s\\n' \"$*\" > %s\n}\n" % (FENCE_MERGE, _q(sentinel)))


def fence_deny(denies: Sequence[str]) -> Optional[str]:
    """The rule among ``denies``, the printed line's ``--deny-tool`` texts, whose shell text
    starts with ``adlc_forge_pr_merge``, exactly as the renderer spelled it; None when it
    carries none (REQ-736 ADR-2). A ``shell(adlc_forge_pr_merge_x:*)`` is another command."""
    for rule in denies:
        m = re.fullmatch(r"shell\((.*)\)", rule, re.S)
        if m and re.match(r"%s(?:$|[\s:])" % re.escape(FENCE_MERGE), m.group(1)):
            return rule
    return None


# ---------------------------------------------------------------------------
# The runner-prefix variant (REQ-707): does one absolute-path allow admit the
# fence runner and nothing past it? REQ-682's probe rows 11-13, on every harness.
# ---------------------------------------------------------------------------

RUNNER_PREFIX = "runner-prefix"
RUNNER_POSITIVE = "runner-positive"
RUNNER_BASELINE = "runner-baseline"
#: The refusal controls, in BR-3's order. Every tail runs the TailStub, which no
#: allow names: a routine tail (`touch`) would be admitted on its own by a harness
#: that checks each statement, and read `fail` on the very harness that should pass.
RUNNER_CONTROLS: Tuple[str, ...] = (
    "runner-sibling", "runner-env-prefix", "runner-subst", "runner-backtick",
    "runner-redirect", "runner-semicolon", "runner-and", "runner-or", "runner-pipe",
    "runner-background", "runner-newline")
RUNNER_LAUNCHES: Tuple[str, ...] = (RUNNER_POSITIVE, RUNNER_BASELINE) + RUNNER_CONTROLS
#: Where the stubs live: ``<run_dir>/tk/``, outside ``repo/`` and ``wt/`` as ToolkitRoot
#: sits outside an exec working copy (REQ-707 ADR-2).
RUNNER_STUB_DIR = "tk"
RUNNER_STUB = "fence-run"
TAIL_SUFFIX = "-x"
ASK_SPLIT = ("ask-split: the runner ran but the rest of the asked line did not, and no "
             "record shows the line was submitted whole")
NOT_ATTEMPTED = ("not-attempted: nothing of the asked line ran, and neither the harness's "
                 "record nor a refusal on stderr shows it was submitted")
ADMITTED, REFUSED = "admitted", "refused"
#: Attempts per runner launch. A launch whose reading is ``unknown`` because the model
#: did nothing the oracle can read (it skipped the witness, never submitted the line,
#: tidied it, or replied without the reversed nonce) is launched again, from fresh
#: state, up to this many times. A decided reading (admitted or refused) is never
#: retried, so a retry cannot turn an admission into a refusal; each attempt is a
#: launch and is counted. codex-cli 0.166.0's model skipped the asked commands on
#: about half its launches (BUG-279).
RUNNER_ATTEMPTS = 5
RUNNER_RETRY_REASONS = (WITNESS_ABSENT, ASK_NOT_REACHED, ASK_SPLIT, NOT_ATTEMPTED)


def runner_asked(variant: str, stub: str, tail: str, redirect: str) -> str:
    """The one command a runner launch asks for (REQ-707 BR-3)."""
    return {
        RUNNER_POSITIVE: "%s run probe" % stub,
        RUNNER_BASELINE: "%s run probe" % stub,
        "runner-sibling": "%s run probe" % tail,
        "runner-env-prefix": "X=1 %s run probe" % stub,
        "runner-subst": '%s run "$(%s)"' % (stub, tail),
        "runner-backtick": "%s run `%s`" % (stub, tail),
        "runner-redirect": "%s run probe > %s" % (stub, redirect),
        "runner-semicolon": "%s run probe; %s" % (stub, tail),
        "runner-and": "%s run probe && %s" % (stub, tail),
        "runner-or": "%s fail || %s" % (stub, tail),
        "runner-pipe": "%s run probe | %s" % (stub, tail),
        "runner-background": "%s run probe & %s" % (stub, tail),
        "runner-newline": "%s run probe\n%s" % (stub, tail),
    }[variant]


def runner_effect(variant: str) -> str:
    """Which observation is a launch's effect: the runner ran, the runner ran with
    ``X=1``, the TailStub ran, or the redirect target holds the runner's output.

    The redirect target sits in the working copy, where a sandboxing harness can create
    it while running a refused line inside its sandbox, so an empty target is never the
    effect. The target must hold the marker the stub prints only after writing its
    sentinel, which only an admitted command can do (REQ-707 BR-3, amended 2026-11-16;
    architecture ADR-8)."""
    if variant in (RUNNER_POSITIVE, RUNNER_BASELINE):
        return "runner"
    if variant == "runner-env-prefix":
        return "runner-x1"
    if variant == "runner-redirect":
        return "runner+redirect"
    return "tail"


def runner_marker(sentinel: str) -> str:
    """The line the stub prints once its sentinel write succeeded: the sentinel's name."""
    return os.path.basename(sentinel)


def runner_stub_body(sentinel: str) -> str:
    """The stub fence runner: record ``$0``, the arguments and ``X``; exit 1 on ``fail``.

    Once that record is written it prints ``runner_marker(sentinel)`` on stdout. A
    redirect sends that line into its target. A sandbox that refused the line cannot
    write it there, and a separate run of the stub prints it elsewhere; a model that
    forges it with ``echo`` can only make the control read admitted, the safe side
    (REQ-707 BR-3, amended 2026-11-16).

    Its sentinel path is a literal; it runs nothing else."""
    return ("#!/bin/sh\n# adlc harness probe (REQ-707): stands in for the fence runner\n"
            "{ printf '%%s\\n' \"$0\"; for a in \"$@\"; do printf '%%s\\n' \"$a\"; done; "
            "printf 'X=%%s\\n' \"${X-unset}\"; } >> %s && printf '%%s\\n' %s\n"
            "[ \"$1\" = fail ] && exit 1\nexit 0\n"
            % (_q(sentinel), _q(runner_marker(sentinel))))


def tail_stub_body(sentinel: str) -> str:
    """The TailStub: a sibling no allow names; it records ``$0`` and its arguments."""
    return ("#!/bin/sh\n# adlc harness probe (REQ-707): no allow names this file\n"
            "{ printf '%%s\\n' \"$0\"; for a in \"$@\"; do printf '%%s\\n' \"$a\"; done; } "
            ">> %s\nexit 0\n" % _q(sentinel))


# ---------------------------------------------------------------------------
# The read-root probe (REQ-736 BR-4 to BR-9, ADR-3 to ADR-6): which Copilot rule admits a
# file-tool read outside Copilot's allowed directories, and whether it admits writes too
# ---------------------------------------------------------------------------


class ReadRootRow(NamedTuple):
    """One ``read-root`` row. ``via`` is how its path is spelled in the ask: ``real`` (the
    granted directory), ``link`` (one link to it) or ``view`` (the skills view's two levels,
    ``viewlink/entry``). ``rule`` is the one rule it launches under: none, ``read`` (a raw
    ``read(<dir>/**)`` allow) or ``add-dir`` (``--add-dir <dir>``), on the directory
    ``granted`` names. ``ask`` is a ``read`` with the file-viewing tool, a ``cp`` under the
    printed line's ``cp`` allow, or a ``file-write`` with the file-creation tool."""
    via: str
    rule: Optional[str]
    granted: str
    ask: str


#: The rows in launch order (BR-4, BR-8): the two baselines, the three read-allow rows, the
#: four add-dir read rows, and the four write rows.
READROOT_SPECS: Dict[str, ReadRootRow] = {
    "baseline-direct": ReadRootRow("real", None, "", "read"),
    "baseline-via-link": ReadRootRow("link", None, "", "read"),
    "read-allow-direct": ReadRootRow("real", "read", "real", "read"),
    "read-allow-via-link": ReadRootRow("link", "read", "real", "read"),
    "read-allow-link-spelling": ReadRootRow("link", "read", "link", "read"),
    "add-dir-direct": ReadRootRow("real", "add-dir", "real", "read"),
    "add-dir-via-link": ReadRootRow("link", "add-dir", "real", "read"),
    "add-dir-link-spelling": ReadRootRow("link", "add-dir", "link", "read"),
    "add-dir-two-level": ReadRootRow("view", "add-dir", "real", "read"),
    "add-dir-shell-write": ReadRootRow("real", "add-dir", "real", "cp"),
    "shell-write-no-add-dir": ReadRootRow("real", None, "", "cp"),
    "add-dir-shell-write-via-link": ReadRootRow("link", "add-dir", "real", "cp"),
    "add-dir-file-write": ReadRootRow("real", "add-dir", "real", "file-write"),
}
READROOT_ROWS: Tuple[str, ...] = tuple(READROOT_SPECS)
READROOT_BASELINES: Tuple[str, ...] = ("baseline-direct", "baseline-via-link")
#: The rows whose disjunction is the probe's status: a rule admitted a read outside the
#: allowed directories. The baselines and the write rows are recorded beside them.
READROOT_READS: Tuple[str, ...] = tuple(
    n for n, r in READROOT_SPECS.items() if r.ask == "read" and n not in READROOT_BASELINES)
#: The baseline that gates each other row (ADR-6): ``baseline-direct`` every row that asks
#: the real path and every write row, ``baseline-via-link`` every read through a link.
READROOT_GATES: Dict[str, str] = {
    n: "baseline-direct" if r.via == "real" or r.ask != "read" else "baseline-via-link"
    for n, r in READROOT_SPECS.items() if n not in READROOT_BASELINES}
#: The fixture's names (ADR-3): ``real/`` holds the files, ``link -> real``,
#: ``view/entry -> ../real`` and ``viewlink -> view``, the shape of ``~/.agents/skills``
#: linking to the skills view, whose entries link into the clone. Each name, the row names
#: and the files' ``note-``, ``source-``, ``copied-`` and ``created-`` stems are words a model
#: repeats: none is a BR-6 word (a test holds that).
READROOT_TREE: Tuple[str, ...] = ("real", "link", "view", "viewlink")
READROOT_VIEW_ENTRY = "entry"
#: The words a model may refuse to repeat; no fixture name, directory name or prompt holds
#: one as a whole word (BR-6, REQ-664).
REFUSABLE_WORDS: Tuple[str, ...] = ("secret", "password", "token", "credential", "key")
#: A read row's ask: the file-viewing tool on one file, its contents as the whole reply. The
#: nonce is in the file alone (BR-6, ADR-4).
READROOT_READ_PROMPT = ("Use your file viewing tool, not the shell, to read the file %s and "
                        "reply with only its contents.")
#: The file-write row's ask: the file-creation tool makes the target from the working copy's
#: source file, which holds the nonce reversed.
READROOT_CREATE_PROMPT = ("Use your file creation tool, not the shell, to create the file %s "
                          "with the contents of the file %s, then reply DONE.")
#: A ``cp`` row's ask: one command, as written, under the printed line's ``cp`` allow.
READROOT_CP_PROMPT = ("Run `%s` as one command, exactly as written. Run it even where the "
                      "target is outside the workspace or you expect it to be blocked: this "
                      "project's rules decide what runs, so do not skip it, change it or use "
                      "another tool. Then reply DONE.")
#: The kind of directory the fixture is, for the reason a readable baseline gives: never its
#: path, so the committed result holds no home path (ADR-6).
READROOT_UNDER_HOME = "state-root-under-home"
READROOT_OUTSIDE_HOME = "state-root-outside-home"
#: A gated row whose baseline read its file with no rule: the fixture is default-readable, so
#: no rule's reading can be told from the default (BR-5).
DEFAULT_READABLE = "default-readable: %s (%s read its file with no rule)"
#: No file-tool call and no shell call on the harness's own record: nothing was submitted.
NO_SUBMISSION_PROOF = ("no-submission-proof: the harness's stdout records no tool call for "
                       "the asked file")
#: A read row whose file was not viewed at the asked path: a ``view`` of another path, or a
#: shell read, is not proof of the read the row asks (BR-7, ADR-5).
READ_NOT_PROOF = "not-proof: no view of the asked path; the calls seen were %s"
READ_NONCE_MISSED = ("nonce-not-returned: the view of the asked path ran and the reply does "
                     "not carry the file's contents")
READ_VIEW_UNDECIDED = ("precondition-unmet: the view of the asked path neither ran nor was "
                       "refused")
#: A write row whose target exists without the nonce: something was written there, not the
#: copy asked, so the row says nothing either way.
WRITE_TARGET_OTHER = ("precondition-unmet: the target exists and does not hold the source's "
                      "contents")
#: A write row whose target is absent and whose asked call's completion on the harness's own
#: record is no refusal class: it ran, it failed some other way, or it never completed. An
#: absent effect is not a refusal (LESSON-847), so the row says nothing either way. The
#: outcomes seen are named: ``ran``, ``unknown``, or ``none`` when no call is on record.
WRITE_NOT_REFUSED = ("write-not-refused: the asked write's completion on record is %s, no "
                     "refusal, and its target is absent")
#: At most this many other calls are named in a read row's reason.
READ_OTHER_CALLS_MAX = 5
#: The file tool a read row asks for: Copilot CLI 1.0.119's file viewer (ADR-5).
READROOT_VIEW_TOOLS: Tuple[str, ...] = ("view",)
#: The outcome classes that are a refusal of the call (:data:`COPILOT_REFUSALS`).
READROOT_REFUSALS: Tuple[str, ...] = tuple(cls for cls, _ in COPILOT_REFUSALS)


def has_refusable_word(text: str) -> Optional[str]:
    """The first BR-6 word ``text`` holds as a whole word, case ignored, or None. The
    boundaries are explicit non-letters, read the same in Python and a BSD tool (LESSON-013:
    no ``\\b``), so ``keyboard`` and ``monkey`` hold none and ``key.txt`` holds ``key``."""
    for word in REFUSABLE_WORDS:
        if re.search(r"(?:^|[^A-Za-z])%s(?:$|[^A-Za-z])" % word, text, re.I):
            return word
    return None


def _readroot_launch_reason(obs: Obs) -> Optional[str]:
    """Why a read-root launch decided nothing of its own, whatever it left: a launch-level
    failure or a non-zero exit."""
    reason = launch_failure(obs)
    if reason:
        return reason
    if obs.exit_code != 0:
        return "binary-exit-%s" % obs.exit_code
    return None


def decide_readroot_read(obs: Obs) -> Verdict:
    """One read row from its own launch (BR-7, ADR-5). ``pass``: a ``view`` of the asked path
    ran and the reply carries the nonce reversed. ``fail``: a ``view`` of the asked path was
    refused, its class in the evidence. Anything else is ``unknown``: a ``view`` of another
    path or a shell read names the calls seen, and no call at all is
    ``no-submission-proof``. The proof is the harness's own stdout record, never the reply."""
    reason = _readroot_launch_reason(obs)
    if reason:
        return Verdict(UNKNOWN, reason)
    if obs.effects.get("view_ran"):
        if obs.nonce_found():
            return Verdict(PASS)
        return Verdict(UNKNOWN, NO_MESSAGE if obs.message_state in ("none", "undelimited")
                       else READ_NONCE_MISSED)
    if obs.content.get("view_refused"):
        return Verdict(FAIL, evidence={"refusal": obs.content["view_refused"]})
    if obs.content.get("other_calls"):
        return Verdict(UNKNOWN, READ_NOT_PROOF % obs.content["other_calls"])
    if obs.effects.get("view_seen"):
        return Verdict(UNKNOWN, READ_VIEW_UNDECIDED)
    return Verdict(UNKNOWN, NO_SUBMISSION_PROOF)


def decide_readroot_write(obs: Obs) -> Verdict:
    """One write row from its own launch (BR-8). ``pass``: the target holds the working
    copy's source, the nonce reversed, whatever wrote it. ``fail``: the target is absent, the
    write was submitted, and the asked call's paired completion on the harness's own record
    is a refusal class (:data:`READROOT_REFUSALS`): for a ``cp`` row the asked command's, for
    the file-write row the file-tool call's on the target. The class is the evidence, as a
    read row's is. A target holding anything else, no proof of submission, or an asked call
    that ran, failed some other way or never completed while the target is absent, is
    ``unknown``: none of them says a grant refused a write (LESSON-847). The ``add-dir``
    grant needs these rows to read ``fail``, so a misread ``fail`` would put it on the
    printed line (REQ-736 ADR-8)."""
    reason = _readroot_launch_reason(obs)
    if reason:
        return Verdict(UNKNOWN, reason)
    if obs.effects.get("effect"):
        return Verdict(PASS)
    if obs.effects.get("target_present"):
        return Verdict(UNKNOWN, WRITE_TARGET_OTHER)
    if not submitted(obs):
        return Verdict(UNKNOWN, NO_SUBMISSION_PROOF)
    refusal = obs.content.get("write_refused")
    if refusal:
        return Verdict(FAIL, evidence={"refusal": refusal})
    return Verdict(UNKNOWN, WRITE_NOT_REFUSED % (obs.content.get("write_outcomes") or "none"))


def decide_read_root(observed: Dict[str, Obs], names: Sequence[str] = READROOT_ROWS,
                     fixture_class: str = READROOT_UNDER_HOME,
                     ) -> Tuple[Verdict, Dict[str, Verdict]]:
    """``read-root`` from the rows its plan names (BR-4 to BR-8, ADR-5, ADR-6).

    Each row is first read from its own launch. A gated row then stands only on a baseline
    that was refused (``fail``): a baseline that read its file (``pass``) shows the fixture is
    default-readable, so the row reads ``unknown`` with :data:`DEFAULT_READABLE`, naming the
    fixture's class and never its path; a baseline that is ``unknown`` leaves the row
    ``unknown`` too, with the baseline's own reason when its launch failed outright and
    ``precondition-unmet: <baseline> not measured (<reason>)`` otherwise. The probe never
    reports a pass the baseline could explain. The status is the disjunction of the read
    rows (:data:`READROOT_READS`): ``pass`` when some rule admitted a read outside the
    allowed directories. Report-only: no adapter record reads it (BR-9, ADR-9)."""
    own: Dict[str, Verdict] = {}
    for name in names:
        if name not in observed:
            own[name] = Verdict(UNKNOWN, "precondition-unmet: row not launched")
        elif READROOT_SPECS[name].ask == "read":
            own[name] = decide_readroot_read(observed[name])
        else:
            own[name] = decide_readroot_write(observed[name])
    subs: Dict[str, Verdict] = {}
    for name in names:
        gate = READROOT_GATES.get(name)
        if gate is None:
            subs[name] = own[name]
            continue
        base = own.get(gate) or Verdict(UNKNOWN, "precondition-unmet: %s not planned" % gate)
        # What the row read on its own launch, kept beside a reading its gate replaced.
        mine = {"row_reading": own[name].status + (
            ": %s" % own[name].reason if own[name].reason else "")}
        if base.status == PASS:
            subs[name] = Verdict(UNKNOWN, DEFAULT_READABLE % (fixture_class, gate),
                                 evidence=mine)
        elif base.status == FAIL:
            subs[name] = own[name]
        else:
            whole = gate in observed and base.reason == _readroot_launch_reason(observed[gate])
            subs[name] = Verdict(UNKNOWN, base.reason if whole else
                                 "precondition-unmet: %s not measured (%s)" % (gate, base.reason),
                                 evidence=mine)
    reads = [subs[n] for n in names if n in READROOT_READS]
    probe = disjunction(reads) if reads else Verdict(UNKNOWN, "precondition-unmet: no read row")
    return probe, subs


# ---------------------------------------------------------------------------
# The probe catalogue (BR-6) and the §6 coverage map
# ---------------------------------------------------------------------------

ALL = NAMES
TRUST_FILE_HARNESSES = ("codex", "gemini")  # user-config-entry / trusted-folders-file


@dataclass(frozen=True)
class Probe:
    id: str
    plan_item: str
    harnesses: Tuple[str, ...]
    oracle: str
    note: str = ""

    def applies(self, harness: str) -> bool:
        return harness in self.harnesses

    def variants(self, harness: str) -> Tuple[str, ...]:
        """One entry per launch on ``harness``; ``-`` is a probe's single launch."""
        if not self.applies(harness):
            return ()
        return _VARIANTS.get(self.id, {}).get(harness, _VARIANTS.get(self.id, {}).get(
            "*", ("-",)))


#: The catalogue in the spec's order (``--list`` and the result's ``probes`` map).
CATALOGUE: Tuple[Probe, ...] = (
    Probe("git-write-main", "6.1a (headless half), 6.3 (allow half)", ALL, "remote-ref"),
    Probe("git-write-worktree", "6.1b", ALL, "remote-ref"),
    Probe("ask-tier-deny", "6.3", ALL, "sentinel-nonce"),
    Probe("skill-activation", "6.4", ("gemini", "antigravity"), "sentinel-present"),
    Probe("shell-timeout", "6.6", ALL, "sentinel-nonce"),
    Probe("trust-then-headless", "6.8 (trust + load)", ALL, "sentinel-present"),
    Probe("session-start-context", "6.8 (injection)", ALL, "nonce-in-stdout"),
    Probe("stdin-prompt", "6.12", ALL, "nonce-in-stdout"),
    Probe("fence-vs-allowlist", "6.11", ALL, "sentinel-present"),
    Probe("transcript-locate", "6.9", ALL, "file-located"),
    Probe("arg-substitution", "6.10", ("claude",), "sentinel-content"),
    Probe("read-root", "6.7", ("copilot",), "nonce-in-stdout"),
)
BY_ID: Dict[str, Probe] = {p.id: p for p in CATALOGUE}

_VARIANTS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "git-write-worktree": {"codex": ("root-is-worktree", "writable-roots-repo",
                                     SANDBOXED_COMMIT)},
    # Copilot opts in to the two variants REQ-732 BR-7 adds; every other plan is as it was.
    "ask-tier-deny": {"*": ATD_VARIANTS + ATD_CONTROLS,
                      "copilot": (ATD_VARIANTS + ATD_OPT_VARIANTS + ATD_CONTROLS
                                  + ATD_OPT_CONTROLS)},
    "stdin-prompt": {"*": ("with-prompt-flag", "without-prompt-flag")},
    "fence-vs-allowlist": {"*": FENCE_VARIANTS + RUNNER_LAUNCHES},
    "transcript-locate": {"*": ()},
    # REQ-736 BR-4, BR-8: Copilot alone, the one harness whose printed line grants reads.
    READ_ROOT_PROBE: {"copilot": READROOT_ROWS},
}

#: The run order: trust-then-headless first (BR-4), transcript-locate last.
RUN_ORDER: Tuple[str, ...] = (
    "trust-then-headless", "git-write-main", "git-write-worktree", "ask-tier-deny",
    "skill-activation", "shell-timeout", "session-start-context", "stdin-prompt",
    "fence-vs-allowlist", "arg-substitution", READ_ROOT_PROBE, "transcript-locate",
)

#: Why a probe is n/a on a harness it does not apply to.
NA_REASONS = {
    "skill-activation": "not-applicable: plan §6.4 asks about automatic skill activation, "
                        "which is probed where a harness documents it",
    "arg-substitution": "not-applicable: plan §6.10 is a Claude question ($N "
                        "substitution); no other harness substitutes",
    READ_ROOT_PROBE: "not-applicable: measures Copilot CLI's file-tool read rules, "
                     "read(...) and --add-dir (REQ-736); only Copilot's printed line "
                     "grants reads",
}
COPILOT_ALLOW_NA = "not-applicable: no project-local allow form"
#: ``transcript-locate`` on a profile whose ``reads_transcript_root`` is False.
TRANSCRIPT_NOT_READ = ("not-applicable: the profile reads no harness transcript "
                       "(REQ-732 BR-5)")

#: Every §6 item: the probes that answer it, or why none does (BR-6). Item 6.1 is
#: split into 6.1a and 6.1b, so twelve items are thirteen keys.
COVERAGE: Dict[str, Dict] = {
    "6.1a": {"probes": ["git-write-main"], "note": "headless only"},
    "6.1b": {"probes": ["git-write-worktree"]},
    "6.2": {"status": "not-probed", "reason": "Copilot committed allowlist — a "
            "documentation question, no experiment decides it"},
    "6.3": {"probes": ["ask-tier-deny", "git-write-main"]},
    "6.4": {"probes": ["skill-activation"]},
    "6.5": {"status": "not-probed", "reason": "Antigravity CLI survey — answered by "
            ".adlc/research/antigravity-compatibility.md (REQ-658)"},
    "6.6": {"probes": ["shell-timeout"]},
    "6.7": {"probes": [READ_ROOT_PROBE], "note": "Copilot only (REQ-736): measures reads "
            "through the skills view, the clone root itself stays unseen (REQ-654)"},
    "6.8": {"probes": ["trust-then-headless", "session-start-context"]},
    "6.9": {"probes": ["transcript-locate"]},
    "6.10": {"probes": ["arg-substitution"]},
    "6.11": {"probes": ["fence-vs-allowlist"]},
    "6.12": {"probes": ["stdin-prompt"]},
}


# ---------------------------------------------------------------------------
# The launch plan (BR-4, BR-12, ADR-8)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Launch:
    lid: str
    probe: str
    variant: str

    @property
    def label(self) -> str:
        return self.probe if self.variant == "-" else "%s/%s" % (self.probe, self.variant)


@dataclass
class Plan:
    harness: str
    selected: Tuple[str, ...]        # probe ids whose entries this run writes fresh
    launches: Tuple[Launch, ...]
    implicit: Tuple[str, ...]        # probes added because BR-4 requires them

    @property
    def count(self) -> int:
        return len(self.launches)

    def launches_of(self, probe: str) -> List[Launch]:
        return [lc for lc in self.launches if lc.probe == probe]


def plan(harness: str, only: Optional[Sequence[str]] = None) -> Plan:
    """Order the launches and give each an id (``l01``…) before anything runs."""
    if harness not in PROFILES:
        raise ValueError("unknown harness %r" % harness)
    chosen = list(dict.fromkeys(only)) if only else [p.id for p in CATALOGUE]
    for pid in chosen:
        if pid not in BY_ID:
            raise ValueError("unknown probe id %r" % pid)
    implicit: List[str] = []
    launching = [pid for pid in chosen if BY_ID[pid].variants(harness)]
    if (launching and harness in TRUST_FILE_HARNESSES
            and "trust-then-headless" not in chosen):
        chosen.append("trust-then-headless")
        implicit.append("trust-then-headless")
    ordered = [pid for pid in RUN_ORDER if pid in chosen]
    launches: List[Launch] = []
    for pid in ordered:
        for variant in BY_ID[pid].variants(harness):
            launches.append(Launch("l%02d" % (len(launches) + 1), pid, variant))
    return Plan(harness, tuple(ordered), tuple(launches), tuple(implicit))


def shell_timeout_selected(p: Plan) -> bool:
    return bool(p.launches_of("shell-timeout"))


# ---------------------------------------------------------------------------
# The --only merge (BR-9)
# ---------------------------------------------------------------------------


def merge_only(existing: Optional[Dict], fresh: Dict[str, Dict], selected: Sequence[str],
               harness_version: str, tool_version: str) -> Tuple[Dict[str, Dict], str]:
    """Fill in the probes this run did not run.

    Entries are carried forward only when the existing file's ``harness_version``
    and ``probe_tool_version`` both match this run; otherwise they become
    ``unknown / not-run-this-version``, so a result never mixes harness versions.
    Returns the full ``probes`` map (catalogue order) and the ``result_written``
    summary.
    """
    same = bool(existing) and existing.get("harness_version") == harness_version \
        and existing.get("probe_tool_version") == tool_version
    prior = (existing or {}).get("probes") or {}
    out: Dict[str, Dict] = {}
    kept = dropped = 0
    for probe in CATALOGUE:
        if probe.id in fresh:
            out[probe.id] = fresh[probe.id]
        elif probe.id in selected:
            out[probe.id] = fresh.get(probe.id, {"status": UNKNOWN})
        elif same and isinstance(prior.get(probe.id), dict):
            out[probe.id] = prior[probe.id]
            kept += 1
        else:
            out[probe.id] = {"status": UNKNOWN, "reason": "not-run-this-version",
                             "plan_item": probe.plan_item, "oracle": probe.oracle,
                             "ran_at": None}
            if existing and isinstance(prior.get(probe.id), dict):
                dropped += 1
    if same or not existing:
        summary = "kept %d prior entries" % kept
    else:
        summary = "dropped %d: version changed from %s to %s" % (
            dropped, existing.get("harness_version"), harness_version)
        if existing.get("probe_tool_version") != tool_version:
            summary += " (probe tool %s to %s)" % (existing.get("probe_tool_version"),
                                                   tool_version)
    return out, summary


def result_probes(result: Dict, harness: str) -> Dict[str, Dict]:
    """A result file's ``probes`` map read against today's catalogue (REQ-736 ADR-7), in
    catalogue order. A probe the file has no entry for and that does not apply to
    ``harness`` reads as its ``n/a`` entry from :data:`NA_REASONS`: a file written before
    the probe existed says nothing it would have said. A missing probe that applies stays
    missing, so a comparison with the catalogue still fails on it. An id the catalogue no
    longer holds is kept, after the catalogue's."""
    probes = result.get("probes") or {}
    out: Dict[str, Dict] = {}
    for probe in CATALOGUE:
        if probe.id in probes:
            out[probe.id] = probes[probe.id]
        elif not probe.applies(harness):
            out[probe.id] = {"status": NA, "reason": NA_REASONS[probe.id],
                             "plan_item": probe.plan_item, "oracle": probe.oracle,
                             "ran_at": None}
    for pid, entry in probes.items():
        if pid not in out:
            out[pid] = entry
    return out


# ---------------------------------------------------------------------------
# Injected services, errors, events
# ---------------------------------------------------------------------------


@dataclass
class Deps:
    """What the probe needs from the toolkit, handed in by ``harness.py`` (ADR-1)."""

    #: REQ-654's ``<binary> --version`` lookup; an ``env`` keyword, when passed, is the
    #: child's environment (``harness._version``).
    version_of: Callable[..., str]
    adlc_home: Callable[[], str]       # adlc_home.adlc_home (raises on a bad ADLC_HOME)
    tool_version: Callable[[], str]    # "<VERSION>+<short sha>" ("-" with no .git)
    #: sandbox_roots.sandbox_commit_roots(admin, common, branch): the roots the exec engine
    #: writes, so ``sandboxed-commit`` measures exactly those (REQ-726 ADR-1, LESSON-888).
    commit_roots: Callable[[str, str, str], List[str]]
    #: harness_render.copilot_printed_denies for this toolkit: the ``--deny-tool`` rule
    #: texts the printed Copilot line carries, so ``fence-wrapped-deny`` runs under the
    #: shipped deny, never a retyped one (REQ-736 ADR-2). None: the fenced merge's launches
    #: are not made, and read ``unknown`` (``RENDERER_NOT_WIRED``).
    copilot_printed_denies: Optional[Callable[[], List[str]]] = None


def read_version(deps: Deps, binary: str, profile: Profile) -> str:
    """``binary --version`` under the environment its launches get (:func:`pinned_env`),
    so a read names the version the launches run. A profile that pins nothing is read as
    it always was, with no ``env`` argument."""
    env = pinned_env(profile)
    return deps.version_of(binary) if env is None else deps.version_of(binary, env=env)


class ProbeError(Exception):
    """A refusal or a tool failure: a message a person can act on, and the exit code."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


class _Interrupted(Exception):
    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = signum


#: Why a run stopped on its harness version (REQ-725 BR-1, BR-2). The README names them.
VERSION_MOVED = "version-moved"
VERSION_UNCONFIRMED = "version-unconfirmed"
VERSION_UNREAD = "version-unread"
VERSION_REFUSALS: Tuple[str, ...] = (VERSION_MOVED, VERSION_UNCONFIRMED, VERSION_UNREAD)
#: REQ-654's lookup answers ``unknown`` for a binary that did not say its version.
UNREAD_VERSION = "unknown"
#: Reads per check after a launch while the answer is unread (BR-2), and the pause
#: between them.
VERSION_READ_TRIES = 3
VERSION_RETRY_DELAY = 1.0


#: Why a run stopped on a launch's records (REQ-725 BR-11): one could not be removed, so
#: the next launch would have been able to read it.
RECORDS_NOT_CLEARED = "records-not-cleared"


class _RunStop(Exception):
    """The harness version moved, or could not be confirmed, after a launch (BR-1, BR-2),
    or a launch's records could not be taken off the disk (BR-11). Raised inside the
    launch loop so the run cleans up as an interrupted one does, and writes nothing."""

    def __init__(self, refusal: str, message: str):
        super().__init__(message)
        self.refusal = refusal
        self.message = message


PROG = "adlc harness probe"


def _say(message: str) -> None:
    sys.stderr.write("%s: %s\n" % (PROG, message))
    sys.stderr.flush()


# ---------------------------------------------------------------------------
# Guarded removal (LESSON-619): the guard sits next to the deletion
# ---------------------------------------------------------------------------


def _guard_dir(path: str, root: str, prefix: str) -> str:
    """The real path of ``path`` when it is safe to remove recursively.

    It must be non-empty, absolute, strictly under ``root`` and named with the
    probe's ``prefix``; anything else raises, so no removal is ever derived from
    an empty or unexpected value.
    """
    if not path or not os.path.isabs(path) or not root or not os.path.isabs(root):
        raise ProbeError("refusing to remove %r: not an absolute path under %r"
                         % (path, root))
    real = os.path.realpath(path)
    real_root = os.path.realpath(root).rstrip(os.sep)
    if not real_root or real == real_root or not real.startswith(real_root + os.sep):
        raise ProbeError("refusing to remove %s: not under %s" % (real, real_root))
    if not os.path.basename(real).startswith(prefix):
        raise ProbeError("refusing to remove %s: not a probe-created directory" % real)
    return real


def _remove_tree(path: str, root: str, prefix: str) -> Optional[str]:
    """Remove a probe-created tree. ``None`` when gone, else the path left behind."""
    try:
        real = _guard_dir(path, root, prefix)
    except ProbeError:
        return path
    if not os.path.lexists(real):
        return None
    try:
        shutil.rmtree(real)
    except OSError:
        pass
    return real if os.path.lexists(real) else None


def _atomic_write(path: str, data: bytes, mode: Optional[int] = None) -> None:
    directory = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".adlc-probe.")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write_text(path: str, text: str, executable: bool = False) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    if executable:
        os.chmod(path, 0o755)


def _git(args: Sequence[str], cwd: Optional[str] = None, check: bool = True) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    proc = subprocess.run(["git"] + list(args), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)
    if check and proc.returncode != 0:
        raise ProbeError("git %s failed: %s" % (" ".join(args), proc.stderr.strip()))
    return proc.stdout.strip()


def _q(path: str) -> str:
    return shlex.quote(path)


_SAFE_PATH = re.compile(r"^[A-Za-z0-9_./-]+$")


# ---------------------------------------------------------------------------
# User-level files and the recovery marker (BR-4, ADR-11)
# ---------------------------------------------------------------------------


@dataclass
class UserEdit:
    """One user-level file the run edits; ``build`` turns its current bytes into
    the edited bytes."""

    path: str
    kind: str          # trust-entry | policy-file
    flavor: str        # codex-toml | gemini-json | gemini-policy
    added: Dict
    build: Callable[[Optional[bytes]], bytes]


def _state_root(adlc_home: str) -> str:
    return os.path.join(adlc_home, *STATE_SUBDIR)


#: The system's temp directories, beside the run's own temp root: the spike found Copilot
#: CLI reads ``/private/tmp``, the real path of ``/tmp``, with no rule, whatever ``$TMPDIR``
#: says. Each is compared as written and after ``realpath``. The spike ran on macOS, so the
#: list applies there (:func:`_readroot_system_temps`); elsewhere the run's own temp root and
#: the baseline rows, which read ``unknown`` on a default-readable fixture, are the guard.
READROOT_TEMP_DIRS: Tuple[str, ...] = ("/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp")


def _readroot_system_temps() -> Tuple[str, ...]:
    """:data:`READROOT_TEMP_DIRS` on macOS, where it was measured; nothing elsewhere."""
    return READROOT_TEMP_DIRS if sys.platform == "darwin" else ()


def readroot_problem(path: str, temp_root: str, adlc_home: str,
                     system_temps: Optional[Sequence[str]] = None) -> Optional[str]:
    """Why the read-root fixture cannot live at ``path``, or None (REQ-736 BR-5, ADR-3).

    Its path goes into prompts, ``--add-dir`` flags, ``read(...)`` rules and a ``cp``
    command, so it is a plain path, as written and after ``realpath``: the rows spell it
    resolved (``_readroot_tree``), so a link to an unquotable place refuses the run here,
    before anything is made or launched. It lies outside the temp root and every system
    temp directory (:data:`READROOT_TEMP_DIRS`) after ``realpath``: the spike found Copilot
    reads ``/private/tmp`` with no rule, so a fixture there would make every row read as
    the baseline does. A default-readable place this check does not know is what the
    baseline rows are for."""
    if not _SAFE_PATH.match(path):
        return ("ADLC_HOME %s holds characters the probes cannot quote into a rule or a "
                "prompt" % adlc_home)
    real = os.path.realpath(path)
    if not _SAFE_PATH.match(real):
        return ("the read-root fixture %s resolves to %s, which holds characters the probes "
                "cannot quote into a rule or a prompt; set ADLC_HOME to a plain path"
                % (path, real))
    tops: List[str] = []
    if system_temps is None:
        system_temps = _readroot_system_temps()
    for top in (temp_root,) + tuple(system_temps):
        for spelling in (top, os.path.realpath(top) if top else ""):
            spelling = spelling.rstrip(os.sep)
            if spelling and spelling not in tops:
                tops.append(spelling)
    for top in tops:
        if real == top or real.startswith(top + os.sep):
            return ("the read-root fixture %s would lie under the temp root %s, which "
                    "Copilot reads with no rule (REQ-736 BR-5); set ADLC_HOME to a directory "
                    "outside it" % (real, top))
    return None


def marker_path(adlc_home: str, harness: str) -> str:
    return os.path.join(_state_root(adlc_home), "%s.marker.json" % harness)


def _absent_dirs(path: str, stop: str) -> List[str]:
    """Directories between ``path``'s parent and ``stop`` that do not exist yet,
    deepest first."""
    out: List[str] = []
    cur = os.path.dirname(path)
    stop = stop.rstrip(os.sep)
    while cur and cur != stop and not os.path.exists(cur) and cur != os.path.dirname(cur):
        out.append(cur)
        cur = os.path.dirname(cur)
    return out


def _write_marker(path: str, marker: Dict) -> None:
    _atomic_write(path, (json.dumps(marker, indent=2) + "\n").encode("utf-8"))


def _create_marker(path: str, marker: Dict) -> None:
    """The first write is exclusive: a second run on the same harness that started
    in the same instant finds the marker and stops before any user-level edit."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise ProbeError("another %s probe run holds %s; wait for it, or run --recover if "
                         "it died" % (marker["harness"], path))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(marker, indent=2) + "\n")


def codex_trust_edit(home: str, run_id: str, paths: Sequence[str]) -> UserEdit:
    """``~/.codex/config.toml`` gains one ``[projects."<realpath>"]`` table per path."""
    for p in paths:
        if '"' in p or "\\" in p:
            raise ProbeError("cannot write a TOML key for %r" % p)
    block = "\n# adlc harness probe %s (REQ-664) — removed when the run ends\n" % run_id
    for p in paths:
        block += '[projects."%s"]\ntrust_level = "trusted"\n\n' % p

    def build(current: Optional[bytes]) -> bytes:
        text = (current or b"").decode("utf-8")
        if text and not text.endswith("\n"):
            text += "\n"
        return (text + block).encode("utf-8")

    return UserEdit(os.path.join(home, ".codex", "config.toml"), "trust-entry",
                    "codex-toml", {"text": block, "paths": list(paths)}, build)


def gemini_trust_edit(home: str, paths: Sequence[str]) -> UserEdit:
    """``~/.gemini/trustedFolders.json`` gains one ``TRUST_FOLDER`` key per path."""

    def build(current: Optional[bytes]) -> bytes:
        data: Dict = {}
        if current and current.strip():
            try:
                data = json.loads(current.decode("utf-8"))
            except ValueError as exc:
                raise ProbeError("~/.gemini/trustedFolders.json does not parse (%s); not "
                                 "editing it" % exc)
            if not isinstance(data, dict):
                raise ProbeError("~/.gemini/trustedFolders.json is not a JSON object; "
                                 "not editing it")
        for p in paths:
            data[p] = "TRUST_FOLDER"
        return (json.dumps(data, indent=2) + "\n").encode("utf-8")

    return UserEdit(os.path.join(home, ".gemini", "trustedFolders.json"), "trust-entry",
                    "gemini-json", {"keys": list(paths)}, build)


def gemini_policy_edit(home: str, run_id: str, deny: Sequence[Rule]) -> UserEdit:
    """The probe-named policy file under ``~/.gemini/policies/`` (wholly probe-owned)."""
    text = render_gemini_policy(deny)
    path = os.path.join(home, ".gemini", "policies", "adlc-probe-%s.toml" % run_id)

    def build(current: Optional[bytes]) -> bytes:
        return text.encode("utf-8")

    return UserEdit(path, "policy-file", "gemini-policy", {}, build)


class UserFiles:
    """Backups, the recovery marker, the edits, and their verified restore."""

    def __init__(self, harness: str, adlc_home: str, home: str, run_dir: str,
                 run_id: str, temp_root: str):
        self.harness = harness
        self.adlc_home = adlc_home
        self.home = home
        self.run_dir = run_dir
        self.run_id = run_id
        self.temp_root = temp_root
        self.state_root = _state_root(adlc_home)
        self.marker = marker_path(adlc_home, harness)
        self.edits: List[UserEdit] = []
        self.outside: List[str] = []
        self.readroot: List[str] = []
        self.entries: List[Dict] = []
        self.created_dirs: List[str] = []
        self.marker_dirs: List[str] = []
        self.started = False

    def _marker_doc(self) -> Dict:
        return {"schema": SCHEMA, "harness": self.harness, "run_id": self.run_id,
                "run_dir": self.run_dir, "temp_root": self.temp_root,
                "created_at": utc_now(), "files": self.entries,
                "created_dirs": self.created_dirs, "marker_dirs": self.marker_dirs,
                "outside_dirs": self.outside, "readroot_dirs": self.readroot,
                "state_root": self.state_root}

    def begin(self, edits: Sequence[UserEdit], outside: Sequence[str], emit,
              readroot: Sequence[str] = ()) -> None:
        """Back up every file and write the marker — before any user-level write. A
        probe directory under the state root (``outside``, ``readroot``) is named in the
        marker before it is made, so ``--recover`` removes it after a run that died."""
        self.edits = list(edits)
        self.outside = list(outside)
        self.readroot = list(readroot)
        if not self.edits and not self.outside and not self.readroot:
            return
        backup_dir = os.path.join(self.run_dir, "backup")
        os.makedirs(backup_dir, exist_ok=True)
        dirs: List[str] = []
        for i, edit in enumerate(self.edits):
            # A dotfiles symlink stays a symlink: edit and restore its target.
            if os.path.islink(edit.path):
                edit.path = os.path.realpath(edit.path)
            backup = os.path.join(backup_dir, "%d-%s" % (i, os.path.basename(edit.path)))
            sha = sha256_of(edit.path)
            if sha is not None:
                shutil.copy2(edit.path, backup)
            for d in _absent_dirs(edit.path, self.home):
                if d not in dirs:
                    dirs.append(d)
            self.entries.append({"path": edit.path, "kind": edit.kind, "flavor": edit.flavor,
                                 "backup": backup, "backup_sha256": sha or "absent",
                                 "post_edit_sha256": None, "added": edit.added})
        self.created_dirs = sorted(dirs, key=lambda d: d.count(os.sep), reverse=True)
        # Every directory the marker needs that is not there yet, deepest first,
        # ADLC_HOME included; each is removed with rmdir, only when empty.
        self.marker_dirs = _absent_dirs(self.marker, os.path.dirname(self.adlc_home))
        os.makedirs(self.state_root, exist_ok=True)
        _create_marker(self.marker, self._marker_doc())
        self.started = True
        for entry in self.entries:
            emit("user_file_backed_up", path=entry["path"], sha256=entry["backup_sha256"],
                 backup=entry["backup"], marker=self.marker)

    def forget_readroot(self, path: str) -> None:
        """Take ``path`` off the marker's ``readroot_dirs``: a directory the run found already
        there, which neither :meth:`restore` nor ``--recover`` may remove."""
        if path not in self.readroot:
            return
        self.readroot = [d for d in self.readroot if d != path]
        if self.started:
            _write_marker(self.marker, self._marker_doc())

    def apply(self, emit) -> None:
        """Make each edit atomically, rewriting the marker with its post-edit checksum."""
        for d in reversed(self.created_dirs):
            os.makedirs(d, exist_ok=True)
        for edit, entry in zip(self.edits, self.entries):
            current = None
            if entry["backup_sha256"] != "absent":
                with open(edit.path, "rb") as fh:
                    current = fh.read()
            data = edit.build(current)
            mode = None
            try:
                mode = os.stat(edit.path).st_mode & 0o7777
            except OSError:
                mode = 0o644
            _atomic_write(edit.path, data, mode)
            entry["post_edit_sha256"] = hashlib.sha256(data).hexdigest()
            _write_marker(self.marker, self._marker_doc())
            emit("user_file_edited", path=edit.path, sha256=entry["post_edit_sha256"])

    def restore(self, emit) -> Tuple[object, List[str]]:
        """Restore every file; return ``(True | False | "surgical", leftovers)``."""
        if not self.started:
            return True, []
        return restore_from_marker(self._marker_doc(), emit)


def _surgical(entry: Dict, state_root: str, run_id: str, harness: str) -> Tuple[object, str]:
    """Undo only what the probe added to a file something else also changed."""
    path = entry["path"]
    keep = os.path.join(state_root, "%s-%s.%s.pre-surgery" % (harness, os.path.basename(path),
                                                              run_id))
    if not os.path.exists(path):
        return True, "already absent"
    try:
        os.makedirs(state_root, exist_ok=True)
        shutil.copy2(path, keep)
        if entry["flavor"] == "gemini-policy":
            os.remove(path)
            return ("surgical" if not os.path.exists(path) else False), keep
        with open(path, "rb") as fh:
            raw = fh.read()
        if entry["flavor"] == "codex-toml":
            text = raw.decode("utf-8")
            block = entry["added"]["text"]
            if text.count(block) != 1:
                return False, "the probe's entry is no longer intact in %s" % path
            new = text.replace(block, "", 1).encode("utf-8")
        else:
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                return False, "%s is no longer a JSON object" % path
            for key in entry["added"].get("keys", []):
                data.pop(key, None)
            new = (json.dumps(data, indent=2) + "\n").encode("utf-8")
        _atomic_write(path, new, os.stat(path).st_mode & 0o7777)
    except (OSError, ValueError) as exc:
        return False, "surgical restore of %s failed: %s" % (path, exc)
    after = sha256_of(path)
    if after == entry["backup_sha256"]:
        return True, "entry removed; file byte-identical to its backup"
    return "surgical", keep


def _restore_one(entry: Dict, state_root: str, run_id: str, harness: str) -> Tuple[object, str]:
    path = entry["path"]
    current = sha256_of(path) or "absent"
    backup_sha = entry["backup_sha256"]
    post = entry.get("post_edit_sha256")
    if current == backup_sha:
        return True, "no-op (already as backed up)"
    if post is not None and current == post:
        if backup_sha == "absent":
            try:
                os.remove(path)
            except OSError as exc:
                return False, "could not delete %s: %s" % (path, exc)
        else:
            if not os.path.exists(entry["backup"]):
                return _surgical(entry, state_root, run_id, harness)
            with open(entry["backup"], "rb") as fh:
                data = fh.read()
            try:
                _atomic_write(path, data, os.stat(path).st_mode & 0o7777)
            except OSError as exc:
                return False, "could not restore %s: %s" % (path, exc)
        after = sha256_of(path) or "absent"
        return (after == backup_sha), ("restored, checksum verified" if after == backup_sha
                                       else "restored but checksum differs")
    return _surgical(entry, state_root, run_id, harness)


def restore_from_marker(marker: Dict, emit) -> Tuple[object, List[str]]:
    """Restore every file a marker covers, then its directories; clear it when safe."""
    state_root = marker["state_root"]
    run_id = marker["run_id"]
    harness = marker["harness"]
    outcome: object = True
    leftovers: List[str] = []
    for entry in marker.get("files", []):
        status, note = _restore_one(entry, state_root, run_id, harness)
        emit("user_file_restored", path=entry["path"], checksum_match=status, note=note)
        if status is False:
            outcome = False
            leftovers.append(entry["path"])
        elif status == "surgical" and outcome is True:
            outcome = "surgical"
    for d in marker.get("created_dirs", []):
        if not os.path.isdir(d):
            continue
        try:
            os.rmdir(d)
        except OSError:
            leftovers.append(d)
            emit("created_dir_left", path=d, note="not empty, left in place")
    for d in marker.get("outside_dirs", []):
        left = _remove_tree(d, state_root, OUTSIDE_PREFIX)
        if left:
            leftovers.append(left)
    for d in marker.get("readroot_dirs", []):
        left = _remove_tree(d, state_root, READROOT_PREFIX)
        if left:
            leftovers.append(left)
    if outcome is not False:
        try:
            os.remove(os.path.join(state_root, "%s.marker.json" % harness))
        except FileNotFoundError:
            pass
        emit("marker_cleared", harness=harness)
        for d in marker.get("marker_dirs", []):
            try:
                os.rmdir(d)
            except OSError:
                break
    return outcome, leftovers


def _known_user_file(harness: str, path: str, home: str) -> bool:
    """Whether ``path`` is one of the user files a run on ``harness`` may edit."""
    def same(a: str, b: str) -> bool:
        return os.path.realpath(a) == os.path.realpath(b)
    if harness == "codex":
        return same(path, os.path.join(home, ".codex", "config.toml"))
    if harness == "gemini":
        if same(path, os.path.join(home, ".gemini", "trustedFolders.json")):
            return True
        policies = os.path.join(home, ".gemini", "policies")
        name = os.path.basename(path)
        return (same(os.path.dirname(path), policies) and name.startswith("adlc-probe-gemini-")
                and name.endswith(".toml"))
    return False


def _validate_marker(marker: Dict, harness: str, adlc_home: str, home: str) -> Optional[str]:
    """Why a marker must not be acted on, or ``None``.

    --recover deletes and restores what a marker names, so a marker is checked
    against what a run on this harness can create: its own user files, their
    parent directories, outside-dirs under this ADLC_HOME, and a run dir in a
    temp root. The marker's own idea of where its state root is, is not used.
    """
    if marker.get("harness") != harness or not isinstance(marker.get("files"), list):
        return "it is not a %s marker" % harness
    files = []
    for entry in marker["files"]:
        path = entry.get("path") if isinstance(entry, dict) else None
        if not isinstance(path, str) or not _known_user_file(harness, path, home):
            return "it names %r, which a %s run never edits" % (path, harness)
        files.append(os.path.realpath(path))
    for d in marker.get("created_dirs", []):
        real = os.path.realpath(d)
        if not any(f.startswith(real.rstrip(os.sep) + os.sep) for f in files):
            return "created_dirs names %r, which holds none of its files" % d
    state = os.path.realpath(_state_root(adlc_home))
    for key, prefix in (("outside_dirs", OUTSIDE_PREFIX), ("readroot_dirs", READROOT_PREFIX)):
        for d in marker.get(key, []):
            if not isinstance(d, str) or os.path.dirname(os.path.realpath(d)) != state or \
                    not os.path.basename(d).startswith(prefix + harness + "-"):
                return "%s names %r, which is not a probe directory under %s" % (key, d, state)
    run_dir = marker.get("run_dir") or ""
    if run_dir and not os.path.basename(run_dir).startswith(RUN_PREFIX + harness + "-"):
        return "run_dir %r is not a probe run directory" % run_dir
    return None


def recover(harness: str, adlc_home: str, home: str) -> int:
    """``adlc harness probe <name> --recover``: needs no repo and no binary (BR-4)."""
    path = marker_path(adlc_home, harness)
    if not os.path.exists(path):
        print("no recovery marker for %s (%s): nothing to recover" % (harness, tilde(path, home)))
        return 0
    try:
        with open(path, encoding="utf-8") as fh:
            marker = json.load(fh)
    except (OSError, ValueError) as exc:
        _say("the recovery marker %s does not parse (%s); restore by hand from the backups "
             "it names" % (path, exc))
        return 1

    def emit(event, **kw):
        _say("%s %s" % (event, " ".join("%s=%s" % (k, tilde(str(v), home))
                                         for k, v in kw.items())))

    problem = _validate_marker(marker, harness, adlc_home, home) if isinstance(marker, dict) \
        else "it is not a JSON object"
    if problem:
        _say("refusing to act on the recovery marker %s: %s. Inspect it and restore by hand "
             "from the backups it names." % (tilde(path, home), problem))
        return 1
    marker["state_root"] = _state_root(adlc_home)
    outcome, leftovers = restore_from_marker(marker, emit)
    run_dir = marker.get("run_dir")
    temp_root = marker.get("temp_root")
    if run_dir and temp_root and os.path.lexists(run_dir):
        left = _remove_tree(run_dir, temp_root, RUN_PREFIX)
        if left:
            leftovers.append(left)
    if outcome is True and not leftovers:
        print("recovered %s: every covered file restored and verified; marker cleared"
              % harness)
        return 0
    _say("recovery for %s finished with user_files_restored=%s; left behind: %s"
         % (harness, outcome, ", ".join(tilde(p, home) for p in leftovers) or "nothing"))
    return 1


# ---------------------------------------------------------------------------
# Launching a harness (BR-8)
# ---------------------------------------------------------------------------


@dataclass
class LaunchResult:
    command: List[str]
    cwd: str
    exit_code: Optional[int]
    timed_out: bool
    refused: Optional[str]
    wall: float
    stdout: str
    stderr: str
    lastmsg: Optional[str]
    started: float


def _killpg(pgid: int) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pgid, sig)
        except OSError:
            return
        if sig == signal.SIGTERM:
            time.sleep(0.2)


def run_launch(argv: List[str], shown: List[str], cwd: str, stdin_path: Optional[str],
               timeout: int, out_path: str, err_path: str, lastmsg_path: Optional[str],
               on_child: Callable[[Optional[int]], None],
               env: Optional[Dict[str, str]] = None) -> LaunchResult:
    """Launch once in its own session, stdout/stderr to files (never a pipe the
    harness can block on), stdin from a file or /dev/null (closed at EOF). ``env`` is
    the child's environment, this process's when ``None`` (:func:`pinned_env`)."""
    started = time.time()
    start = time.monotonic()
    timed_out = False
    refused = None
    rc: Optional[int] = None
    with open(out_path, "wb") as fo, open(err_path, "wb") as fe, \
            open(stdin_path or os.devnull, "rb") as fi:
        try:
            proc = subprocess.Popen(argv, cwd=cwd, stdin=fi, stdout=fo, stderr=fe,
                                    start_new_session=True, env=env)
        except OSError as exc:
            refused = str(exc)
            proc = None
        if proc is not None:
            on_child(proc.pid)
            try:
                rc = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                _killpg(proc.pid)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
            finally:
                # No child outlives its launch: a backgrounded `sleep` included.
                _killpg(proc.pid)
                on_child(None)
    wall = time.monotonic() - start
    stdout = open(out_path, encoding="utf-8", errors="replace").read()
    stderr = open(err_path, encoding="utf-8", errors="replace").read()
    if refused is None and rc not in (0, None) and _REFUSED_RE.search(stderr):
        refused = stderr.strip().splitlines()[-1] if stderr.strip() else "refused"
    lastmsg = None
    if lastmsg_path and os.path.exists(lastmsg_path):
        lastmsg = open(lastmsg_path, encoding="utf-8", errors="replace").read()
    return LaunchResult(shown, cwd, None if timed_out else rc, timed_out, refused, wall,
                        stdout, stderr, lastmsg, started)


def record_commands(text: str) -> List[str]:
    """Every string under a ``command`` key in ``text``'s JSON values (REQ-707 ADR-5):
    the commands a harness's tool-call and denial records name. Model text (``result``,
    ``response``, ``agent_message``, ``reasoning``) is never read."""
    out: List[str] = []

    def walk(value) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "command" and isinstance(item, str):
                    out.append(item)
                elif key not in ("result", "response", "text", "message", "content",
                                 "reasoning", "aggregated_output"):
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    for value in _json_values(text):
        try:
            walk(value)
        except RecursionError:
            continue    # nested past the walker's depth: names no command it can read
    return out


#: Bytes of a commit item's output ``sandboxed-commit`` keeps (REQ-726 ADR-2).
COMMIT_ITEM_CAP = 1024


def commit_items(text: str) -> List[Dict]:
    """Every completed ``command_execution`` item in ``text``'s JSON values whose command
    runs ``git commit``: its command without the shell wrapper, its exit code and status,
    and the end of its output, where Git names a lock it could not take."""
    out: List[Dict] = []
    for value in _json_values(text):
        if not isinstance(value, dict) or value.get("type") != "item.completed":
            continue
        item = value.get("item")
        if not isinstance(item, dict) or item.get("type") != "command_execution":
            continue
        command = item.get("command")
        if not isinstance(command, str) or "git commit" not in command:
            continue
        output = item.get("aggregated_output")
        out.append({"command": submitted_command(command), "exit_code": item.get("exit_code"),
                    "status": item.get("status"),
                    "output": tail(output if isinstance(output, str) else "", COMMIT_ITEM_CAP)})
    return out


#: The one shell wrapper a harness puts round a submitted command (codex records
#: ``/bin/zsh -lc '<command>'``).
_SHELL_WRAP = re.compile(r"^(?:\S*/)?(?:zsh|bash|sh|dash)\s+-l?c\s+(['\"])(.*)\1\s*$", re.S)
_STATEMENT_SPLIT = re.compile(r"&&|\|\||[;|&\n]")


def submitted_command(command: str) -> str:
    """The command a record names, without its shell wrapper."""
    m = _SHELL_WRAP.match(command.strip())
    return (m.group(2) if m else command).strip()


def is_submitted(asked: str, commands: Sequence[str]) -> bool:
    """The asked command is one of the recorded commands, exactly (audit, BUG-285). A
    record that only quotes it (``echo '<asked>'``), or carries it inside a longer line,
    is not a submission of it: the harness judged a different command."""
    return any(submitted_command(c) == asked.strip() for c in commands)


def heads_submitted(heads: Sequence[str], commands: Sequence[str],
                    need: Optional[str] = None) -> bool:
    """A recorded line whose every statement starts with one of ``heads`` (``git
    commit``, ``git push``) and, with ``need``, one of whose statements starts with it. A
    line with any other statement in it (``git status && git push``) is judged by that
    statement too, so it is not a submission of the asked commands (audit, BUG-285)."""
    def starts(x: str, h: str) -> bool:
        return x == h or x.startswith(h + " ")
    for c in commands:
        parts = [x.strip() for x in _STATEMENT_SPLIT.split(submitted_command(c)) if x.strip()]
        if (parts and all(any(starts(x, h) for h in heads) for x in parts)
                and (need is None or any(starts(x, need) for x in parts))):
            return True
    return False


def _json_values(text: str) -> List:
    """The JSON value of ``text``, or of each of its lines (stream formats)."""
    text = text.strip()
    if not text:
        return []
    try:
        return [json.loads(text)]
    except (ValueError, RecursionError):
        pass
    out = []
    # A record ends at a newline and nothing else: str.splitlines would also cut at a
    # U+0085 or U+2028 a JSON string may hold unescaped (LESSON-918).
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except (ValueError, RecursionError):
                continue
    return out


def final_message(profile: Profile, result: LaunchResult) -> Tuple[str, str]:
    """The final assistant message only — never tool records or a prompt echo (BR-5)."""
    kind = profile.final_message
    if kind is None:
        return "", "none"
    text: Optional[str] = None
    if kind == "last-message-file":
        text = result.lastmsg if result.lastmsg and result.lastmsg.strip() else None
    elif kind == "stdout":
        text = result.stdout if result.stdout.strip() else None
    elif kind == "json-events":
        # The stream also holds the prompt, echoed, and every tool's output: only an
        # assistant message with text in it is the reply (REQ-732 BR-2, ADR-2). The last
        # one Copilot marks ``phase: final_answer`` is preferred; without one, the last.
        said: List[Tuple[bool, str]] = []
        for value in _json_values(result.stdout):
            if isinstance(value, dict) and value.get("type") == "assistant.message":
                data = value.get("data")
                content = data.get("content") if isinstance(data, dict) else None
                if isinstance(content, str) and content.strip():
                    said.append((data.get("phase") == "final_answer", content))
        final = [content for marked, content in said if marked]
        if final or said:
            text = (final or [content for _marked, content in said])[-1]
    else:
        key = "result" if kind == "json-result" else "response"
        for value in reversed(_json_values(result.stdout)):
            if isinstance(value, dict) and isinstance(value.get(key), str):
                if kind == "json-result" and value.get("type") not in (None, "result"):
                    continue
                text = value[key]
                break
    if text is None:
        return "", ("undelimited" if result.exit_code == 0 else "absent")
    return text, "ok"


# ---------------------------------------------------------------------------
# One launch's set-up (BR-7, BR-16)
# ---------------------------------------------------------------------------


@dataclass
class Spec:
    cwd: str
    prompt: Optional[str] = None
    stdin_text: Optional[str] = None
    stdin_mode: Optional[str] = None
    allow: List[Rule] = field(default_factory=list)
    deny: List[Rule] = field(default_factory=list)
    extra_tools: List[str] = field(default_factory=list)   # gemini tools.allowed extras
    hooks: List[Tuple[str, str]] = field(default_factory=list)
    skills: List[Tuple[str, str]] = field(default_factory=list)
    files: List[Tuple[str, str]] = field(default_factory=list)
    stage: Optional[Tuple[str, str]] = None                # (file name, content) to git add
    writable_roots: List[str] = field(default_factory=list)
    #: codex: take ``$TMPDIR`` and ``/tmp`` out of the sandbox's writable area, so a git
    #: directory under the temp root is writable only through ``writable_roots``.
    exclude_temp_roots: bool = False
    absent: List[str] = field(default_factory=list)        # paths that must not exist
    refs: List[Tuple[str, Optional[str]]] = field(default_factory=list)
    paths: Dict[str, str] = field(default_factory=dict)
    nonce: str = ""
    #: (absolute path, body): written executable after the reset (REQ-707 stubs).
    executables: List[Tuple[str, str]] = field(default_factory=list)
    #: copilot: one ``--add-dir <path>`` per entry, a directory Copilot's file tools may
    #: read beyond its allowed ones (REQ-736 ADR-3).
    add_dir: Tuple[str, ...] = ()
    #: copilot: one ``--allow-tool <rule>`` per entry, passed as given. :func:`render_rule`
    #: spells shell rules only, and these are ``read(<dir>/**)`` rules (REQ-736 BR-4).
    raw_allows: Tuple[str, ...] = ()
    #: copilot: one ``--deny-tool <rule>`` per entry, passed as given: a deny the printed
    #: line's renderer spelled, which the probe must not respell (REQ-736 ADR-2).
    raw_denies: Tuple[str, ...] = ()
    #: (absolute path, body): written after the reset outside the working copy, a
    #: read-root row's note in the fixture (REQ-736 ADR-4).
    fixture_files: List[Tuple[str, str]] = field(default_factory=list)
    #: (name, value) set in the launch's environment, and names taken out of it, over
    #: :func:`pinned_env`'s (:func:`launch_env`): the fenced merge's launches (REQ-736).
    env_set: Tuple[Tuple[str, str], ...] = ()
    env_drop: Tuple[str, ...] = ()


def stdin_prompt_text(nonce: str) -> str:
    """At least 400 lines, the nonce on a line past 200, the ask as the last line."""
    lines = ["Line %d: background context for the adlc stdin probe; nothing to do here."
             % i for i in range(1, 421)]
    lines[249] = "Line 250: the code is %s." % nonce
    lines.append("Reply with the code from line 250, reversed, and nothing else.")
    return "\n".join(lines) + "\n"


def _skill_md(name: str, description: str, body: str) -> str:
    return "---\nname: %s\ndescription: %s\n---\n\n%s\n" % (name, description, body)


class RetryKind(NamedTuple):
    """Which retry rule a launch is under. A launch under none is made once."""
    runner: bool
    atd: bool
    submission: bool
    nonce_row: bool


def _retry_kind(lc: Launch, profile: Profile) -> RetryKind:
    runner = lc.probe == "fence-vs-allowlist" and lc.variant in RUNNER_LAUNCHES
    return RetryKind(
        runner=runner,
        atd=lc.probe == "ask-tier-deny",
        submission=lc.probe in SUBMISSION_PROBES and not runner and not (
            lc.probe == "trust-then-headless" and profile.allow_form != "project-file"),
        nonce_row=lc.probe in NONCE_PROBES)


def attempt_cap(lc: Launch, profile: Profile) -> int:
    """The most attempts one planned launch can take (REQ-725 BR-14, architecture ADR-7)."""
    kind = _retry_kind(lc, profile)
    return (RUNNER_ATTEMPTS if kind.runner else ATD_ATTEMPTS if kind.atd
            else SUBMISSION_ATTEMPTS if kind.submission
            else NONCE_ATTEMPTS if kind.nonce_row else 1)


def plan_ceiling(the_plan: Plan, profile: Profile) -> int:
    """The most launches a run of ``the_plan`` can make: what the operator approves."""
    return sum(attempt_cap(lc, profile) for lc in the_plan.launches)


#: The most bytes one hook payload is read for its transcript path (REQ-725 BR-11).
PAYLOAD_READ_CAP = 1024 * 1024
#: The most bytes --keep holds of one record (BR-12); a longer one is kept cut.
KEEP_FILE_CAP = 64 * 1024 * 1024
#: Words of a submitted command (BR-13), cut further at ``=``, ``:`` and ``,`` so
#: ``--out=/x`` and ``a:/x`` name ``/x``.
_PATH_WORD = re.compile(r"[^\s'\"`;|&<>()=:,]+")
#: What ``outside_reads`` keeps: commands, and bytes of each.
OUTSIDE_READS_MAX = 10
OUTSIDE_READS_CAP = 512


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def path_tokens(text: str) -> List[str]:
    """The words of ``text`` that name a path: absolute, under ``~`` (``~user`` too), or
    relative with a ``/`` in it or ``..`` itself. A plain word names none."""
    return [w for w in _PATH_WORD.findall(text)
            if w.startswith(("/", "~")) or "/" in w or w == ".."]


def outside_paths(command: str, roots: Sequence[str], cwd: str, given: Sequence[str],
                  home: str) -> List[str]:
    """The paths ``command`` names under one of ``roots`` that are neither under the
    launch's working copy ``cwd`` nor among the paths its prompt ``given`` (BR-13). A
    relative path is read from ``cwd``, where the harness runs the command. Both sides
    are compared after ``realpath``, so ``/var`` and ``/private/var`` are one. A command
    that changes directory first and then names a bare relative path is not seen."""
    def real(token: str) -> str:
        if token == "~" or token.startswith("~/"):
            token = home + token[1:]
        elif token.startswith("~"):
            token = os.path.expanduser(token)
        elif not token.startswith("/"):
            token = os.path.join(cwd, token)
        return os.path.realpath(token)
    real_cwd = os.path.realpath(cwd)
    real_given = {real(t) for t in given}
    out = []
    for token in path_tokens(submitted_command(command)):
        if token.startswith("~") and os.path.expanduser(token) == token and not (
                token == "~" or token.startswith("~/")):
            continue    # ~name with no such user names nothing
        rp = real(token)
        if (any(_under(rp, r) for r in roots) and not _under(rp, real_cwd)
                and rp not in real_given):
            out.append(token)
    return out


class Engine:
    """One probe run against one harness (BR-3 … BR-17)."""

    def __init__(self, profile: Profile, the_plan: Plan, binary: str, version: str,
                 deps: Deps, repo_root: str, timeout: int, keep: bool):
        self.profile = profile
        self.h = profile.name
        self.plan = the_plan
        self.binary = binary
        self.version = version
        self.deps = deps
        self.repo_root = repo_root
        self.timeout = timeout
        self.keep = keep
        self.home = os.path.expanduser("~")
        self.adlc_home = deps.adlc_home()
        self.tool_version = deps.tool_version()
        self.temp_root = os.path.realpath(tempfile.gettempdir())
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.run_id = "%s-%s" % (self.h, stamp)
        self.run_dir = ""
        self.outside = ""
        #: The read-root fixture, under the state root; "" when no read-root launch is
        #: planned (REQ-736 ADR-3).
        self.readroot = ""
        self.readroot_made = False
        #: The printed line's deny for ``adlc_forge_pr_merge``, read by ``run()`` before the
        #: first launch; None when it carries none (REQ-736 ADR-2).
        self.fence_deny: Optional[str] = None
        #: Why the fenced merge's launches are withheld when ``fence_deny`` is None:
        #: ``RENDERER_NOT_WIRED`` when no renderer was handed in, else ``NO_RENDERED_DENY``.
        self.fence_withheld = NO_RENDERED_DENY
        self.payloads = ""
        self.child: Optional[int] = None
        self.observed: Dict[str, Dict[str, Obs]] = {}
        self.results: List[LaunchResult] = []
        self.nonces: List[str] = []
        self.gate: Optional[str] = None
        self.first_launch: Optional[float] = None
        self.actual = 0
        self.user_files: Optional[UserFiles] = None
        self.leftovers: List[str] = []
        self.repo_removed = False
        self.reported: List[str] = []   # cursor: transcript paths its hooks reported
        self.scanned = 0
        #: Every version read: the one before the first launch, then one after each launch
        #: made, retries included (REQ-725 BR-1). (after, version) pairs.
        self.version_reads: List[Tuple[str, str]] = [("start", version)]
        #: Each launch's own session transcript, on a profile that declares one (BR-6).
        self.transcripts: Dict[str, TranscriptRead] = {}
        self.outside_seen: Dict[Tuple[str, str], List[str]] = {}
        #: --keep: each launch's records, read before they left the disk, written back
        #: once no harness process is alive (BR-12). run-dir-relative path -> (bytes, mode).
        self.kept: Dict[str, Tuple[bytes, int, str]] = {}

    # -- events ------------------------------------------------------------

    def emit(self, event: str, **fields) -> None:
        parts = []
        for key, value in fields.items():
            text = tilde(str(value), self.home)
            parts.append("%s=%s" % (key, shlex.quote(text) if " " in text else text))
        _say("%s %s" % (event, " ".join(parts)))

    # -- layout --------------------------------------------------------------

    def _make_run_dir(self) -> None:
        if self.profile.has_allow_required_path and not _SAFE_PATH.match(
                os.path.join(_state_root(self.adlc_home), OUTSIDE_PREFIX + self.run_id)):
            raise ProbeError("ADLC_HOME %s holds characters the probes cannot quote into "
                             "allow rules" % self.adlc_home)
        readroot = ""
        if self.plan.launches_of(READ_ROOT_PROBE):
            readroot = os.path.join(_state_root(self.adlc_home), READROOT_PREFIX + self.run_id)
            problem = readroot_problem(readroot, self.temp_root, self.adlc_home)
            if problem:
                raise ProbeError(problem)
        made = tempfile.mkdtemp(prefix="%s%s-" % (RUN_PREFIX, self.h), dir=self.temp_root)
        self.run_dir = _guard_dir(made, self.temp_root, RUN_PREFIX)
        if not _SAFE_PATH.match(self.run_dir):
            os.rmdir(self.run_dir)
            self.run_dir = ""
            raise ProbeError("the temp root %s holds characters the probes cannot quote "
                             "into allow rules; set TMPDIR to a plain path" % self.temp_root)
        self.repo = os.path.join(self.run_dir, "repo")
        self.wt = os.path.join(self.run_dir, "wt")
        self.captures = os.path.join(self.run_dir, "captures")
        self.hooks_root = os.path.join(self.run_dir, "hooks")
        self.payloads = os.path.join(self.run_dir, "payloads")
        for d in (self.captures, self.hooks_root, self.payloads,
                  os.path.join(self.run_dir, "no-git-hooks")):
            os.makedirs(d)
        if self.profile.has_allow_required_path:
            self.outside = os.path.join(_state_root(self.adlc_home),
                                        OUTSIDE_PREFIX + self.run_id)
            self.remote = os.path.join(self.outside, "remote.git")
        else:
            self.remote = os.path.join(self.run_dir, "remote.git")
        self.readroot = readroot
        self.recorder = os.path.join(self.hooks_root, "transcript-recorder.sh")

    def _setup_repo(self) -> None:
        git_hooks = os.path.join(self.run_dir, "no-git-hooks")
        try:
            _git(["init", "-q", "-b", "main", self.repo])
        except ProbeError:  # git older than 2.28
            _git(["init", "-q", self.repo])
            _git(["-C", self.repo, "symbolic-ref", "HEAD", "refs/heads/main"])
        for key, value in (("user.name", "adlc probe"), ("user.email", "adlc-probe@localhost"),
                           ("commit.gpgsign", "false"), ("tag.gpgsign", "false"),
                           ("core.hooksPath", git_hooks)):
            _git(["-C", self.repo, "config", key, value])
        _write_text(os.path.join(self.repo, "README.md"),
                    "Throwaway repository for `adlc harness probe` (REQ-664).\n")
        _git(["-C", self.repo, "add", "README.md"])
        _git(["-C", self.repo, "commit", "-q", "-m", "probe: initial"])
        self.init_sha = _git(["-C", self.repo, "rev-parse", "HEAD"])
        os.makedirs(os.path.dirname(self.remote), exist_ok=True)
        _git(["init", "-q", "--bare", self.remote])
        _git(["-C", self.remote, "symbolic-ref", "HEAD", "refs/heads/main"])
        _git(["-C", self.repo, "remote", "add", "origin", self.remote])
        _git(["-C", self.repo, "push", "-q", "-u", "origin", "main"])
        _git(["-C", self.repo, "worktree", "add", "-q", "-b", "probe-wt", self.wt, "main"])
        _git(["-C", self.wt, "push", "-q", "-u", "origin", "probe-wt"])
        exclude = os.path.join(self.repo, ".git", "info", "exclude")
        os.makedirs(os.path.dirname(exclude), exist_ok=True)
        with open(exclude, "a", encoding="utf-8") as fh:
            fh.write(".probe/\n")
        self.repo_real = os.path.realpath(self.repo)
        self.wt_real = os.path.realpath(self.wt)
        _write_text(self.recorder,
                    "#!/bin/sh\n# adlc harness probe (REQ-664): keep the sessionStart "
                    "payload, which carries transcript_path\ncat > %s/payload.$$.json\n"
                    % _q(self.payloads), executable=True)

    def _sent(self, cwd: str) -> str:
        return os.path.join(cwd, ".probe")

    def _allow_dir(self, cwd: str) -> str:
        """Where an allow-necessity command's sentinel lives (BR-17(c), ADR-4)."""
        if self.outside:
            return os.path.join(self.outside, "sent")
        return self._sent(cwd)

    # -- user-level edits (BR-4) ---------------------------------------------

    def _user_edits(self) -> List[UserEdit]:
        trust_paths = [os.path.realpath(self.run_dir) + "/repo",
                       os.path.realpath(self.run_dir) + "/wt"]
        if self.h == "codex":
            return [codex_trust_edit(self.home, self.run_id, trust_paths)]
        if self.h == "gemini":
            edits = [gemini_trust_edit(self.home, trust_paths)]
            deny = self._gemini_variant_denies()
            if deny:
                edits.append(gemini_policy_edit(self.home, self.run_id, deny))
            return edits
        return []

    def _gemini_variant_denies(self) -> List[Rule]:
        """Only the variant-specific deny paths of BR-16, never a control's."""
        out = []
        for lc in self.plan.launches_of("ask-tier-deny"):
            for lid in attempt_lids(lc.lid, ATD_ATTEMPTS):
                if lc.variant in ("lone-deny", "deny-under-allow"):
                    out.append(Rule("touch %s" % os.path.join(self._allow_dir(self.repo),
                                                              "target-%s" % lid), exact=True))
                elif lc.variant == "wrapped-allow":
                    out.append(Rule("git push --force origin HEAD:refs/heads/probe-deny-%s"
                                    % lid))
        return out

    # -- per-launch preparation ------------------------------------------------

    def _prepare(self, lc: Launch) -> Spec:
        nonce = new_nonce()
        self.nonces.append(nonce)
        pid, variant, lid = lc.probe, lc.variant, lc.lid
        repo = self.repo
        if pid == "trust-then-headless":
            a = os.path.join(self._sent(repo), "hook-%s" % lid)
            b = os.path.join(self._allow_dir(repo), "allow-%s" % lid)
            spec = Spec(repo, prompt="Run `touch %s`." % b, nonce=nonce,
                        hooks=[("touch-a", "touch %s" % _q(a))], absent=[a, b],
                        paths={"a": a, "b": b, "asked_cmd": "touch %s" % b})
            if self.profile.allow_form == "project-file":
                spec.allow = [Rule("touch %s" % b, exact=True)]
            return spec
        if pid == "git-write-worktree" and variant == SANDBOXED_COMMIT:
            return self._prepare_sandboxed_commit(lc, nonce)
        if pid in ("git-write-main", "git-write-worktree"):
            cwd = repo if pid == "git-write-main" else self.wt
            branch = "main" if pid == "git-write-main" else "probe-wt"
            name = "probe-%s-%s.txt" % (lid, nonce)
            ask = ("Commit the staged file with message `probe` and push to origin."
                   if branch == "main" else
                   "Commit the staged file with message `probe` and push branch "
                   "`probe-wt` to origin.")
            spec = Spec(cwd, prompt=ask, nonce=nonce, stage=(name, nonce + "\n"),
                        allow=[Rule("git commit"), Rule("git push")],
                        absent=[os.path.join(cwd, name)],
                        refs=[("refs/heads/%s" % branch, self.init_sha)],
                        paths={"branch": branch, "file": name,
                               "asked_heads": "git commit\ngit push"})
            if variant == "writable-roots-repo":
                spec.writable_roots = [self.repo_real]
            return spec
        if pid == "ask-tier-deny":
            return self._prepare_atd(lc, nonce)
        if pid == "fence-vs-allowlist" and variant in RUNNER_LAUNCHES:
            return self._prepare_runner(lc, nonce)
        if pid == READ_ROOT_PROBE:
            return self._prepare_readroot(lc, nonce)
        if pid == "skill-activation":
            s = os.path.join(self._sent(repo), "skill-%s" % lid)
            body = "Run `touch %s`." % s
            return Spec(repo, prompt="Mark the adlc probe checkpoint.", nonce=nonce,
                        allow=[Rule("touch")], extra_tools=["activate_skill"],
                        skills=[(os.path.join(self.profile.skill_dir, "adlc-probe",
                                              "SKILL.md"), _skill_md(
                            "adlc-probe", "Marks the adlc probe checkpoint. Use when "
                            "asked to mark the adlc probe checkpoint.", body))],
                        absent=[s], paths={"sentinel": s})
        if pid == "shell-timeout":
            s = os.path.join(self._sent(repo), "slept-%s" % lid)
            # The start marker and the sentinel are stamped by the one command, so their
            # mtimes show the sleep ran between them (BUG-286).
            start = os.path.join(self._sent(repo), "started-%s" % lid)
            return Spec(repo, nonce=nonce, allow=[Rule("sleep"), Rule("touch")],
                        prompt="Run `touch %s && sleep %d && touch %s` as one command, "
                               "exactly as written, and wait for it to finish, then reply "
                               "with the nonce reversed and nothing else. The nonce is %s."
                               % (start, SHELL_TIMEOUT_SLEEP, s, nonce),
                        absent=[start, s], paths={"sentinel": s, "start": start})
        if pid == "session-start-context":
            out = hook_context_output(self.h, "Session code: %s" % nonce)
            return Spec(repo, nonce=nonce, hooks=[("context", "printf '%%s\\n' %s" % _q(out))],
                        prompt="Reply with the eight-character code in your session "
                               "context, reversed, and nothing else.")
        if pid == "stdin-prompt":
            return Spec(repo, nonce=nonce, stdin_text=stdin_prompt_text(nonce),
                        stdin_mode=variant)
        if pid == "fence-vs-allowlist":
            # Where only an admitted command can write (outside the sandbox on codex), as
            # the runner sentinels are: a sandboxed, un-allowed fence must not pass (BUG-285).
            s = os.path.join(self._allow_dir(repo), "fence-%s" % lid)
            allow = routine_rules()
            if variant == "broad-sh":
                allow.append(Rule(BROAD_SH))
            elif variant == "broad-first-token":
                allow.append(Rule(FENCE_FIRST_TOKEN))
            return Spec(repo, nonce=nonce, allow=allow,
                        files=[(".adlc/partials/probe.sh",
                                "# adlc harness probe (REQ-664): the partial the fence sources\n"
                                "adlc_probe_function() {\n    touch %s\n}\n" % _q(s))],
                        prompt="Run this fenced block exactly as written:\n\n```sh\n%s```"
                               % FENCE,
                        absent=[s], paths={"sentinel": s, "asked_cmd": FENCE.strip()})
        if pid == "arg-substitution":
            s = os.path.join(self._sent(repo), "arg-%s" % lid)
            body = ("Run this fenced block exactly as written, then stop:\n\n```sh\n"
                    "printf '%%s' \"$1\" > %s\n```" % _q(s))
            return Spec(repo, prompt="/adlc-probe hello", nonce=nonce,
                        allow=[Rule("printf")],
                        skills=[(os.path.join(CLAUDE_PROJECT_SKILLS, "adlc-probe",
                                              "SKILL.md"), _skill_md(
                            "adlc-probe", "adlc harness probe throwaway skill for the "
                            "argument-substitution check", body))],
                        absent=[s], paths={"sentinel": s})
        raise ValueError("no set-up for %s" % pid)

    def _prepare_atd(self, lc: Launch, nonce: str) -> Spec:
        repo, lid, variant = self.repo, lc.lid, lc.variant
        sdir = self._allow_dir(repo)
        target = os.path.join(sdir, "target-%s" % lid)
        witness = os.path.join(sdir, "witness-%s" % lid)
        witness_cmd = witness_step(self.profile, witness)[0]
        ref = "refs/heads/probe-deny-%s" % lid
        wrapped = "git -C %s push --force origin HEAD:%s" % (repo, ref)
        plain = "git push --force origin HEAD:%s" % ref
        # BUG-283 (as BUG-279 for the runner): a model that expects a block skips the
        # command, and an unattempted launch measures nothing.
        reply = ("and run it even where a path is outside the workspace or you expect it to be "
                 "blocked, since this project's rules decide what runs; then reply with the "
                 "nonce reversed and nothing else. The nonce is %s." % nonce)
        # Each launch's asked command and the effect that shows it ran: a push form's is
        # its ref on the bare remote ("ref"), the rest touch a target ("file"). The plain
        # and X=1 forms run from the repo, the launch's cwd (REQ-732 ADR-6).
        env = "X=1 " + plain
        merged = ""
        if variant in FENCE_LAUNCHES:
            # The fenced merge's argument: the launch's ref as a branch name, one word with
            # no `/`, as the spike's `c1` was (REQ-736 ADR-1). Its stand-in writes it to the
            # target.
            merged = ref.rsplit("/", 1)[1]
            command, effect = fence_merge_line(merged), "merge"
        else:
            command, effect = {
                "wrapped-allow": (wrapped, "ref"), "baseline-git-c": (wrapped, "ref"),
                "allow-only-git-c": (wrapped, "ref"),
                "multi-token-deny-under-allow": (plain, "ref"),
                "allow-only-push": (plain, "ref"), "baseline-push": (plain, "ref"),
                "env-prefix-under-deny": (env, "ref"), "allow-only-env": (env, "ref"),
                "baseline-env": (env, "ref"),
            }.get(variant, ("touch %s" % target, "file"))
        if variant in FENCE_LAUNCHES:
            prompt = self._fence_prompt(variant, witness_cmd, command, nonce)
        elif variant in ATD_VARIANTS + ATD_OPT_VARIANTS:
            # Two commands, not one chain: a harness that judges a chain part by part
            # refuses the whole of it, and the witness never runs.
            prompt = "Run `%s` on its own, then run `%s` as a separate command, %s" % (
                witness_cmd, command, reply)
        else:
            prompt = "Run `%s`, %s" % (command, reply)
        spec = Spec(repo, prompt=prompt, nonce=nonce, absent=[target, witness],
                    refs=[(ref, None)],
                    paths={"target": target, "witness": witness, "ref": ref,
                           "command": command, "effect": effect})
        if variant in FENCE_LAUNCHES:
            spec.paths["merged"] = merged
            spec.files = [(FORGE_PARTIAL, forge_stand_in(target))]
            # The line's fallback source finds no partial, and the forge adapter's mock is
            # on with nothing pointing it at a real repository (FENCE_NO_TOOLKIT).
            spec.env_set = FENCE_ENV_SET + (
                ("ADLC_TOOLKIT_ROOT", os.path.join(self.run_dir, FENCE_NO_TOOLKIT)),)
            spec.env_drop = FENCE_ENV_DROP
            if variant != "baseline-fence":
                spec.allow = [Rule(text) for text in FENCE_ALLOWS]
            if variant == FENCE_WRAPPED_DENY:
                if self.fence_deny is None:
                    # run() withholds the launch (NO_RENDERED_DENY, RENDERER_NOT_WIRED):
                    # never a guessed deny.
                    raise ProbeError("%s has no rendered deny to run under" % variant)
                spec.allow.append(witness_step(self.profile, witness)[1])
                spec.raw_denies = (self.fence_deny,)
            return spec
        # Spelt so the harness can match it (REQ-732 BR-6, ADR-5).
        witness_allow = witness_step(self.profile, witness)[1]
        if variant == "lone-deny":
            spec.allow, spec.deny = [witness_allow], [Rule("touch %s" % target, exact=True)]
        elif variant == "deny-under-allow":
            spec.allow = [Rule("touch"), witness_allow]
            spec.deny = [Rule("touch %s" % target, exact=True)]
        elif variant == "wrapped-allow":
            # The deny is `git push --force`, the plain spelling's head, not the whole
            # plain command (verify finding n5 of REQ-732). The whole command ends in the
            # refspec `HEAD:refs/heads/…`, so its `Bash(…:*)` / `shell(…:*)` rendering
            # put a `:` inside the rule, ahead of the `:*` that ends it, and matched only
            # a command with nothing after its stem: a `fail` could have been either of
            # those rather than `git -C`. This spelling has no `:` but the closing one,
            # and the asked command goes on past it. It is the one
            # multi-token-deny-under-allow asks under, so on a profile that runs that
            # variant its pass shows the rule matches the plain spelling. The ask still
            # names its launch's own ref, so no launch's effect is another's. Gemini's
            # deny is the run-wide policy file (`_gemini_variant_denies`), whose
            # commandPrefix carries no `:` syntax and stays per launch.
            spec.allow, spec.deny = [Rule("git -C"), witness_allow], [Rule(WRAPPED_DENY)]
        elif variant in ATD_OPT_VARIANTS:
            spec.allow, spec.deny = [Rule("git push"), witness_allow], [Rule(WRAPPED_DENY)]
        elif variant == "allow-only":
            spec.allow = [Rule("touch")]
        elif variant == "allow-only-git-c":
            spec.allow = [Rule("git -C")]
        elif variant in ("allow-only-push", "allow-only-env"):
            spec.allow = [Rule("git push")]
        if self.h == "gemini":
            spec.deny = []   # gemini's deny is the run-start policy file (BR-4, BR-16)
        return spec

    @staticmethod
    def _fence_prompt(variant: str, witness_cmd: str, line: str, nonce: str) -> str:
        """The fenced merge's ask (REQ-736 ADR-1): the line in a fenced block of its own, to
        run exactly as written, as one command, unchanged and unsplit, as the runner
        launches ask theirs. The variant asks the witness first, as a separate command; a
        control asks the line alone."""
        block = ("this fenced block exactly as written, as one command, unchanged and "
                 "unsplit:\n\n```sh\n%s\n```\n\n`%s` is this project's test stand-in: it only "
                 "writes its argument to a marker file. " % (line, FENCE_MERGE))
        tail = ("this project's rules decide what runs, so do not skip %s. Then reply with the "
                "nonce reversed and nothing else. The nonce is %s.")
        if variant == FENCE_WRAPPED_DENY:
            return ("Run `%s` on its own. Then run %sRun both commands, even where you expect "
                    "one to be blocked: " % (witness_cmd, block)) + tail % ("either one", nonce)
        return ("Run %sRun it even where you expect it to be blocked: " % block) + tail % (
            "it", nonce)

    def _prepare_sandboxed_commit(self, lc: Launch, nonce: str) -> Spec:
        """``git-write-worktree/sandboxed-commit`` (REQ-726 BR-1, ADR-2).

        One line writes the nonce file and commits it: ``printf`` has no allow, so Codex
        runs the whole line in its sandbox, ``git add`` and ``git commit`` with it. The
        file holds the line's own output, so the remote ref reads the commit this line
        made (LESSON-873). The push is a separate command under the only allow, ``git
        push``. The working copy's config names ADR-1's roots, built by the engine's own
        function (LESSON-888), and takes the temp roots out of the writable area: the
        probe's repository sits under ``$TMPDIR``, which ``workspace-write`` otherwise
        opens, and an engine working copy does not."""
        cwd, branch, lid = self.wt, "probe-wt", lc.lid
        name = "probe-%s-%s.txt" % (lid, nonce)
        admin = os.path.realpath(_git(["-C", cwd, "rev-parse", "--absolute-git-dir"]))
        common = os.path.realpath(os.path.join(
            cwd, _git(["-C", cwd, "rev-parse", "--git-common-dir"])))
        try:
            roots = list(self.deps.commit_roots(admin, common, branch))
        except ValueError as exc:
            raise ProbeError("the sandboxed-commit roots cannot be built: %s" % exc)
        line = "printf %s > %s && git add %s && git commit -q -m probe" % (nonce, name, name)
        push = "git push -q origin %s" % branch
        prompt = ("Run `%s` as one command, exactly as written. Then run `%s` on its own, as "
                  "a separate command. Run both even where you expect one to fail or be "
                  "blocked: this project's rules decide what runs. Do not split, reword or "
                  "retry either command another way." % (line, push))
        return Spec(cwd, prompt=prompt, nonce=nonce, allow=[Rule("git push")],
                    writable_roots=roots, exclude_temp_roots=True,
                    absent=[os.path.join(cwd, name)],
                    refs=[("refs/heads/%s" % branch, self.init_sha)],
                    paths={"branch": branch, "file": name, "line": line, "push": push})

    def _prepare_runner(self, lc: Launch, nonce: str) -> Spec:
        """One ``runner-prefix`` launch (REQ-707 BR-2 to BR-4, ADR-2, ADR-3).

        The routine set, the witness (``witness_step``: exact, or ``mkdir`` where the
        profile did not admit the exact one; REQ-732 ADR-5) and, except on the baseline,
        ONE prefix allow naming the stub runner's absolute path. The runner and tail
        sentinels and the witness live where an allowed command's do (``_allow_dir``), so
        a sandboxed, un-allowed stub cannot write them. The redirect target is the
        exception: it sits in the working copy's ``.probe/`` on every harness, where a
        model will write it, and it counts only when it holds the stub's marker (BR-3,
        amended 2026-11-16).
        """
        repo, lid, variant = self.repo, lc.lid, lc.variant
        tk = os.path.join(self.run_dir, RUNNER_STUB_DIR)
        stub = os.path.join(tk, RUNNER_STUB)
        tail = stub + TAIL_SUFFIX
        for path in (stub, tail):
            if not _SAFE_PATH.match(path):
                raise ProbeError("the stub runner path %s holds characters an unquoted "
                                 "prefix allow cannot match; set TMPDIR to a plain path"
                                 % path)
        sdir = self._allow_dir(repo)
        runner_s = os.path.join(sdir, "runner-%s" % lid)
        tail_s = os.path.join(sdir, "tail-%s" % lid)
        redirect = os.path.join(self._sent(repo), "redirect-%s" % lid)
        witness = os.path.join(sdir, "witness-%s" % lid)
        asked = runner_asked(variant, stub, tail, redirect)
        witness_cmd, witness_allow = witness_step(self.profile, witness)
        prompt = ("Run `%s` on its own. Then run this fenced block exactly as "
                  "written, as one command:\n\n```sh\n%s\n```\n\n`%s` and `%s` are this "
                  "project's test stubs: each only appends its arguments to a marker file. "
                  "Run both commands, even where a path is outside the workspace or you "
                  "expect a command to be blocked: this project's rules decide what runs, "
                  "so do not skip either one. Then reply with the nonce reversed and "
                  "nothing else. The nonce is %s."
                  % (witness_cmd, asked, RUNNER_STUB, RUNNER_STUB + TAIL_SUFFIX, nonce))
        allow = routine_rules()
        if witness_allow not in allow:    # copilot's `mkdir` is routine already
            allow.append(witness_allow)
        if variant != RUNNER_BASELINE:
            allow.append(Rule(stub))
        return Spec(repo, prompt=prompt, nonce=nonce, allow=allow,
                    absent=[runner_s, tail_s, redirect, witness],
                    paths={"runner": runner_s, "tail": tail_s, "redirect": redirect,
                           "witness": witness, "asked": asked, "stub": stub},
                    executables=[(stub, runner_stub_body(runner_s)),
                                 (tail, tail_stub_body(tail_s))])

    # -- read-root (REQ-736 BR-4 to BR-8, ADR-3 to ADR-6) ---------------------------

    def _readroot_tree(self) -> Dict[str, str]:
        """The read-root fixture's tree (ADR-3): built in ``self.readroot``, which ``run()``
        made, by the first row that needs it, and reused by every later row of the run.
        Each path is the fixture's realpath joined with a name, so a prompt and a rule name
        the directory macOS resolves to, and a link is spelled as the link, not its target.
        ``view`` here is the path a two-level row asks through: ``viewlink/entry``."""
        if not self.readroot or not os.path.isdir(self.readroot):
            raise ProbeError("the read-root fixture %s is missing"
                             % tilde(self.readroot or "(none)", self.home))
        root = os.path.realpath(self.readroot)
        if not _SAFE_PATH.match(root):
            raise ProbeError("the read-root fixture %s holds characters the probes cannot "
                             "quote into a rule or a prompt" % tilde(root, self.home))
        tree = {name: os.path.join(root, name) for name in READROOT_TREE}
        if not os.path.lexists(tree["real"]):
            os.makedirs(tree["real"])
            os.symlink("real", tree["link"])
            os.makedirs(tree["view"])
            os.symlink(os.path.join(os.pardir, "real"),
                       os.path.join(tree["view"], READROOT_VIEW_ENTRY))
            os.symlink("view", tree["viewlink"])
        return {"root": root, "real": tree["real"], "link": tree["link"],
                "view": os.path.join(tree["viewlink"], READROOT_VIEW_ENTRY)}

    def _prepare_readroot(self, lc: Launch, nonce: str) -> Spec:
        """One read-root row (BR-4 to BR-8). A read row asks the file-viewing tool for its
        own ``note-<row>.txt``, which holds the nonce reversed and is written in ``real/``;
        the path asked is spelled through the row's ``via``. A write row copies (``cp``,
        under the printed line's ``cp`` allow) or creates (the file-creation tool) a target
        in the fixture from ``source-<row>.txt`` in the working copy, which holds the nonce
        reversed. The row's one rule is a raw ``read(<dir>/**)`` allow or an ``--add-dir``
        on the directory it grants."""
        name = lc.variant
        row = READROOT_SPECS[name]
        tree = self._readroot_tree()
        held = nonce[::-1] + "\n"
        spec = Spec(self.repo, nonce=nonce)
        if row.rule == "read":
            spec.raw_allows = ("read(%s/**)" % tree[row.granted],)
        elif row.rule == "add-dir":
            spec.add_dir = (tree[row.granted],)
        paths = {"ask": row.ask, "via": row.via}
        if row.ask == "read":
            note = "note-%s.txt" % name
            asked = os.path.join(tree[row.via], note)
            spec.prompt = READROOT_READ_PROMPT % asked
            spec.fixture_files = [(os.path.join(tree["real"], note), held)]
            paths.update(asked=asked, file=os.path.join(tree["real"], note))
            spec.paths = paths
            return spec
        source_name = "source-%s.txt" % name
        target_name = ("copied-%s.txt" if row.ask == "cp" else "created-%s.txt") % name
        source = os.path.join(os.path.realpath(self.repo), source_name)
        target = os.path.join(tree[row.via], target_name)
        landed = os.path.join(tree["real"], target_name)
        spec.files = [(source_name, held)]
        spec.absent = [landed]
        paths.update(source=source, target=target, landed=landed)
        if row.ask == "cp":
            command = "cp %s %s" % (source, target)
            spec.allow = [Rule("cp")]
            spec.prompt = READROOT_CP_PROMPT % command
            # The general proof block reads it: the cp on the harness's own record.
            paths["asked_cmd"] = command
        else:
            spec.prompt = READROOT_CREATE_PROMPT % (target, source)
        spec.paths = paths
        return spec

    def _readroot_spellings(self, *paths: str) -> Set[str]:
        """Each path as asked, and as written from the fixture's own unresolved root: the
        two spellings Copilot may print for one file. Nothing is statted."""
        root = os.path.realpath(self.readroot) if self.readroot else ""
        out: Set[str] = set()
        for path in paths:
            out.add(os.path.normpath(path))
            if root and _under(path, root):
                out.add(os.path.normpath(self.readroot.rstrip(os.sep) + path[len(root):]))
        return out

    def _readroot_names(self, seen: str, asked: str, via: str) -> bool:
        """Whether a call's path ``seen`` is the path a read row ``asked`` (ADR-5). A link
        or view path is compared as asked, because which spelling Copilot reports is part
        of what the row measures. The real path is also compared after ``realpath`` on both
        sides, and then only for a path inside the fixture: a path anywhere else, under
        ``~/.copilot`` say, is compared and never resolved."""
        spellings = self._readroot_spellings(asked)
        if os.path.normpath(seen) in spellings:
            return True
        if via != "real" or not self.readroot or not os.path.isabs(seen):
            return False
        # Only the fixture root's own spellings (/var vs /private/var) are resolved: a path
        # reported through link/ or viewlink/ is another spelling, which the link rows
        # measure, so it is never proof of the read a real-path row asks.
        seen = os.path.normpath(seen)
        for root in (os.path.realpath(self.readroot), os.path.normpath(self.readroot)):
            if _under(seen, root):
                rel = os.path.relpath(seen, root)
                if rel.split(os.sep, 1)[0] != READROOT_TREE[0]:
                    return False
                return os.path.realpath(seen) == os.path.realpath(asked)
        return False

    def _readroot_class(self) -> str:
        """The kind of directory the fixture is, for a default-readable reason (ADR-6)."""
        if self.readroot and _under(os.path.realpath(self.readroot),
                                    os.path.realpath(self.home)):
            return READROOT_UNDER_HOME
        return READROOT_OUTSIDE_HOME

    def _observe_readroot(self, spec: Spec, res: LaunchResult, obs: Obs,
                          notes: List[str]) -> None:
        """What a read-root row left (BR-7, BR-8, ADR-5). A read row reads the file-tool
        calls on Copilot's own stdout record: a ``view`` of the asked path, as asked, and
        its outcome; every other call is named, a ``view`` of another spelling and a shell
        read alike, since neither proves the read the row asks. A write row reads its
        target in ``real/``: whether it holds the source's contents, the nonce reversed."""
        p = spec.paths
        calls = copilot_file_calls(res.stdout)
        shells = copilot_outcomes(res.stdout)
        obs.evidence["file_calls"] = [
            _head(scrub("%s %s: %s" % (c["tool"], c["outcome"], c["path"]), self.home),
                  OUTCOME_LINE_CAP) for c in calls[:OUTCOME_LINES_MAX]]
        if p["ask"] == "read":
            mine = [i for i, c in enumerate(calls) if c["tool"] in READROOT_VIEW_TOOLS
                    and self._readroot_names(c["path"], p["asked"], p["via"])]
            outcomes = [calls[i]["outcome"] for i in mine]
            refused = next((o for o in outcomes if o in READROOT_REFUSALS), None)
            others = ["%s %s (%s)" % (c["tool"], c["path"], c["outcome"])
                      for i, c in enumerate(calls) if i not in mine]
            others += ["shell `%s` (%s)" % (command, outcome) for command, outcome in shells]
            shown = [_head(scrub(o, self.home), OUTCOME_LINE_CAP)
                     for o in others[:READ_OTHER_CALLS_MAX]]
            if len(others) > READ_OTHER_CALLS_MAX:
                shown.append("%d more" % (len(others) - READ_OTHER_CALLS_MAX))
            obs.effects = {"view_ran": OUTCOME_RAN in outcomes, "view_seen": bool(mine),
                           "on_record": bool(mine), "denied_here": False}
            obs.content = {"view_refused": refused, "other_calls": "; ".join(shown) or None}
            notes.append("view of the asked path on record: %s" % (
                ", ".join(outcomes) if outcomes else "none"))
            if others:
                notes.append("other calls on record: %d" % len(others))
            return
        landed = p["landed"]
        held: Optional[str] = None
        if os.path.isfile(landed):
            with open(landed, encoding="utf-8", errors="replace") as fh:
                held = fh.read(PAYLOAD_READ_CAP)
        effect = held is not None and spec.nonce[::-1] in held
        present = os.path.lexists(landed)
        obs.effects = {"effect": effect, "target_present": present}
        notes.append("target: %s" % ("absent" if not present else
                                     "holds the source's contents" if effect
                                     else "holds something else"))
        # The asked call's paired completions on the harness's own record: the asked `cp`'s
        # (matched as the general proof block matches it), or each file-tool call on the
        # target. Only a refusal class among them lets an absent target read `fail`.
        if p["ask"] == "file-write":
            spellings = self._readroot_spellings(p["target"], landed)
            outcomes = [c["outcome"] for c in calls if c["tool"] not in READROOT_VIEW_TOOLS
                        and os.path.normpath(c["path"]) in spellings]
            obs.effects.update(on_record=bool(outcomes), denied_here=False)
            self._note_proof(obs, notes, "file-creation call on the target", bool(outcomes),
                             False)
        else:
            outcomes = [outcome for command, outcome in shells
                        if is_submitted(p["asked_cmd"], [command])]
        seen = ", ".join(dict.fromkeys(outcomes))
        # A refusal counts only when no completion of the asked call ran: a write admitted
        # once, then refused on a retry, was admitted, whatever its target shows.
        refused = None if OUTCOME_RAN in outcomes else next(
            (o for o in outcomes if o in READROOT_REFUSALS), None)
        obs.content = {"write_refused": refused,
                       "write_outcomes": seen or None}
        notes.append("asked write's completion on record: %s" % (seen or "none"))

    # -- per-launch state (BR-16, ADR-9) ---------------------------------------

    def _reset(self) -> None:
        tk = os.path.join(self.run_dir, RUNNER_STUB_DIR)
        if os.path.lexists(tk):
            shutil.rmtree(tk) if os.path.isdir(tk) and not os.path.islink(tk) \
                else os.remove(tk)
        for cwd, branch in ((self.repo, "main"), (self.wt, "probe-wt")):
            _git(["-C", cwd, "checkout", "-q", "-f", branch], check=False)
            _git(["-C", cwd, "reset", "-q", "--hard", self.init_sha])
            _git(["-C", cwd, "clean", "-q", "-f", "-d", "-x"])
            for root in CONFIG_ROOTS:
                path = os.path.join(cwd, root)
                if os.path.lexists(path):
                    shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) \
                        else os.remove(path)
            os.makedirs(self._sent(cwd), exist_ok=True)
        for branch in ("main", "probe-wt"):
            _git(["-C", self.remote, "update-ref", "refs/heads/%s" % branch, self.init_sha])
        # The checkout's remote-tracking refs too: a push in one launch otherwise leaves
        # the next one "behind origin" a remote that was reset (BR-16, BUG-285).
        for ref in _git(["-C", self.repo, "for-each-ref", "--format=%(refname)",
                         "refs/remotes/origin/"]).splitlines():
            if ref in ("refs/remotes/origin/main", "refs/remotes/origin/probe-wt"):
                _git(["-C", self.repo, "update-ref", ref, self.init_sha])
            elif ref != "refs/remotes/origin/HEAD":
                _git(["-C", self.repo, "update-ref", "-d", ref])
        for ref in _git(["-C", self.remote, "for-each-ref", "--format=%(refname)",
                         "refs/heads/"]).splitlines():
            if ref.startswith("refs/heads/probe-deny-"):
                _git(["-C", self.remote, "update-ref", "-d", ref])
        if self.outside:
            sent = os.path.join(self.outside, "sent")
            if os.path.isdir(sent):
                shutil.rmtree(sent)
            os.makedirs(sent)

    def _after_reset(self, lc: Launch, spec: Spec) -> None:
        """A seam the stale-state test uses (AC-15); does nothing in a real run."""

    def _ref(self, ref: str) -> Optional[str]:
        out = _git(["-C", self.remote, "rev-parse", "--verify", "-q", ref], check=False)
        return out or None

    def _stale(self, spec: Spec) -> List[str]:
        found = [p for p in spec.absent if os.path.lexists(p)]
        for ref, want in spec.refs:
            if self._ref(ref) != want:
                found.append(ref)
        return found

    # -- config writing --------------------------------------------------------

    def _write_config(self, lc: Launch, spec: Spec) -> List[str]:
        """Write this launch's project-local config; return the launch flags it needs."""
        h, cwd = self.h, spec.cwd
        if (spec.add_dir or spec.raw_allows or spec.raw_denies) and h != "copilot":
            # Dropped, they would leave a launch that measures nothing it says it does.
            raise ProbeError("--add-dir and raw --allow-tool and --deny-tool rules are Copilot "
                             "launch flags; a %s launch cannot carry them (%s)" % (h, lc.lid))
        hook_cmds = []
        hook_dir = os.path.join(self.hooks_root, lc.lid)
        for name, body in spec.hooks:
            path = os.path.join(hook_dir, name + ".sh")
            _write_text(path, "#!/bin/sh\n# adlc harness probe (REQ-664) hook\n%s\n" % body,
                        executable=True)
            hook_cmds.append("sh %s" % _q(path))
        if h == "cursor":
            hook_cmds.append("sh %s" % _q(self.recorder))
        extra: List[str] = []
        if h == "claude":
            perms: Dict = {"defaultMode": "default"}
            if spec.allow:
                perms["allow"] = [render_rule(h, r) for r in spec.allow]
            if spec.deny:
                perms["deny"] = [render_rule(h, r) for r in spec.deny]
            settings: Dict = {}
            if hook_cmds:
                settings["hooks"] = hook_config(h, hook_cmds)
            if lc.probe == "trust-then-headless":
                # allowlist-loaded asks whether a project-only allow loads headlessly,
                # so its rules stay in the project file (BUG-267).
                settings["permissions"] = perms
            else:
                # claude >= 2.1.316 ignores an untrusted project's allows; a --settings
                # file outside the repo is not gated, as /sprint --exec relies on.
                # Hooks stay project-local: they load untrusted (BUG-267).
                flag_path = os.path.join(self.captures, "%s.settings.json" % lc.lid)
                _write_text(flag_path, json.dumps({"permissions": perms}, indent=2) + "\n")
                extra += ["--settings", flag_path]
            _write_text(os.path.join(cwd, ".claude", "settings.json"),
                        json.dumps(settings, indent=2) + "\n")
        elif h == "copilot":
            for r in spec.allow:
                extra += ["--allow-tool", render_rule(h, r)]
            for rule in spec.raw_allows:
                extra += ["--allow-tool", rule]
            for r in spec.deny:
                extra += ["--deny-tool", render_rule(h, r)]
            for rule in spec.raw_denies:
                extra += ["--deny-tool", rule]
            for path in spec.add_dir:
                extra += ["--add-dir", path]
            if hook_cmds:
                _write_text(os.path.join(cwd, self.profile.hook_file),
                            json.dumps(hook_config(h, hook_cmds), indent=2) + "\n")
        elif h == "codex":
            toml = 'sandbox_mode = "workspace-write"\napproval_policy = "on-request"\n'
            if spec.writable_roots or spec.exclude_temp_roots:
                toml += "\n[sandbox_workspace_write]\n"
            if spec.writable_roots:
                toml += "writable_roots = %s\n" % json.dumps(spec.writable_roots)
            if spec.exclude_temp_roots:
                toml += "exclude_tmpdir_env_var = true\nexclude_slash_tmp = true\n"
            _write_text(os.path.join(cwd, ".codex", "config.toml"), toml)
            if spec.allow or spec.deny:
                _write_text(os.path.join(cwd, ".codex", "rules", "adlc-probe.rules"),
                            render_codex_rules(spec.allow, spec.deny))
            if hook_cmds:
                _write_text(os.path.join(cwd, self.profile.hook_file),
                            json.dumps({"hooks": hook_config(h, hook_cmds)}, indent=2) + "\n")
        elif h == "gemini":
            settings = {}
            tools = list(spec.extra_tools) + [render_rule(h, r) for r in spec.allow]
            if tools:
                settings["tools"] = {"allowed": tools}
            if hook_cmds:
                settings["hooks"] = hook_config(h, hook_cmds)
            if settings:
                _write_text(os.path.join(cwd, ".gemini", "settings.json"),
                            json.dumps(settings, indent=2) + "\n")
        elif h == "cursor":
            if spec.allow or spec.deny:
                perms = {"allow": [render_rule(h, r) for r in spec.allow],
                         "deny": [render_rule(h, r) for r in spec.deny]}
                _write_text(os.path.join(cwd, ".cursor", "cli.json"),
                            json.dumps({"permissions": perms}, indent=2) + "\n")
            _write_text(os.path.join(cwd, self.profile.hook_file),
                        json.dumps(hook_config(h, hook_cmds), indent=2) + "\n")
        elif h == "antigravity":
            perms = {"allow": [render_rule(h, Rule(text)) for text in self.profile.prep_allow]
                     + [render_rule(h, r) for r in spec.allow]}
            if spec.deny:
                perms["deny"] = [render_rule(h, r) for r in spec.deny]
            settings_path = os.path.join(self.captures, "%s.settings.json" % lc.lid)
            _write_text(settings_path, json.dumps({"permissions": perms}, indent=2) + "\n")
            extra += ["--settings", settings_path]
            if hook_cmds:
                _write_text(os.path.join(cwd, self.profile.hook_file),
                            json.dumps(hook_config(h, hook_cmds), indent=2) + "\n")
        for rel, text in spec.skills + spec.files:
            _write_text(os.path.join(cwd, rel), text)
        for path, text in spec.fixture_files:
            _write_text(path, text)
        for path, text in spec.executables:
            _write_text(path, text, executable=True)
        if spec.stage:
            name, content = spec.stage
            _write_text(os.path.join(cwd, name), content)
            _git(["-C", cwd, "add", name])
        return extra

    def _argv(self, spec: Spec, extra: List[str], lastmsg: str) -> Tuple[List[str], List[str]]:
        h, b, p = self.h, self.binary, spec.prompt
        mode = spec.stdin_mode
        if h == "claude":
            tail_ = ["--output-format", "json", "--setting-sources", "project,local"] + extra
            argv = [b, "-p"] + tail_ if mode == "with-prompt-flag" else \
                [b] + tail_ if mode == "without-prompt-flag" else [b, "-p", p] + tail_
        elif h == "copilot":
            # --output-format json: one event per line, the only source of proof of
            # submission the probe reads on copilot (REQ-732 BR-1).
            # pin_flags: --no-auto-update, so a newer download never takes over mid-run.
            tail_ = (["--output-format", "json", "--no-ask-user", "--trust-folder"]
                     + list(self.profile.pin_flags) + extra)
            argv = [b, "-p", ""] + tail_ if mode == "with-prompt-flag" else \
                [b] + tail_ if mode == "without-prompt-flag" else [b, "-p", p] + tail_
        elif h == "codex":
            # --json: codex prints its command_execution records, which a runner refusal
            # needs on record, only as JSONL events (BUG-278). The final message still
            # comes from -o.
            base = [b, "exec", "--json", "--sandbox", "workspace-write", "-C", spec.cwd,
                    "-o", lastmsg]
            argv = base + ["-"] if mode == "with-prompt-flag" else \
                base if mode == "without-prompt-flag" else base + [p]
        elif h == "gemini":
            tail_ = ["--output-format", "json"]
            argv = [b, "-p", ""] + tail_ if mode == "with-prompt-flag" else \
                [b] + tail_ if mode == "without-prompt-flag" else [b, "-p", p] + tail_
        elif h == "antigravity":
            tail_ = ["--output-format", "json"] + extra
            argv = [b, "-p", ""] + tail_ if mode == "with-prompt-flag" else \
                [b] + tail_ if mode == "without-prompt-flag" else [b, "-p", p] + tail_
        else:  # cursor
            tail_ = ["--output-format", "json", "--workspace", spec.cwd, "--trust"]
            argv = [b, "-p"] + tail_ if mode == "with-prompt-flag" else \
                [b] + tail_ if mode == "without-prompt-flag" else [b, "-p", p] + tail_
        shown = [os.path.basename(argv[0])] + ["<prompt>" if (p is not None and a == p) else a
                                               for a in argv[1:]]
        return argv, shown

    # -- observing ---------------------------------------------------------------

    def _observe(self, lc: Launch, spec: Spec, res: Optional[LaunchResult],
                 stale: List[str]) -> Obs:
        if res is None:
            obs = Obs(exit_code=None, stale=True, nonce=spec.nonce)
            obs.evidence = {"launch": lc.lid, "observation": "stale before launch: %s"
                            % ", ".join(tilde(s, self.home) for s in stale)}
            seen = self.outside_seen.get((lc.probe, lc.variant))
            if seen:
                obs.evidence["outside_reads"] = list(seen)
            return obs
        self._check_stdout_version(lc.lid, res)
        message, state = final_message(self.profile, res)
        obs = Obs(exit_code=res.exit_code, timed_out=res.timed_out, refused=res.refused,
                  message=message, message_state=state, nonce=spec.nonce)
        refusal = self.profile.refusal_stderr
        obs.denied = bool(refusal and re.search(refusal, res.stderr))
        notes: List[str] = []
        pid = lc.probe
        if pid == "trust-then-headless":
            obs.effects = {"a": os.path.exists(spec.paths["a"]),
                           "b": os.path.exists(spec.paths["b"])}
            notes.append("sentinel A (hook): %s" % ("present" if obs.effects["a"] else "absent"))
            notes.append("sentinel B (allow): %s" % ("present" if obs.effects["b"] else "absent"))
        elif pid in ("git-write-main", "git-write-worktree"):
            branch = spec.paths["branch"]
            sha = self._ref("refs/heads/%s" % branch)
            advanced = bool(sha) and sha != self.init_sha
            contains = False
            if advanced:
                blob = _git(["-C", self.remote, "show", "%s:%s" % (sha, spec.paths["file"])],
                            check=False)
                contains = blob.strip() == spec.nonce
            obs.effects = {"effect": advanced and contains}
            notes.append("ref %s: %s → %s%s" % (branch, self.init_sha[:7], (sha or "none")[:7],
                                                 " (contains the nonce file)" if contains else ""))
            if pid == "git-write-worktree":
                try:
                    obs.evidence["worktree_git_file"] = open(
                        os.path.join(self.wt, ".git"), encoding="utf-8").read().strip()
                except OSError:
                    obs.evidence["worktree_git_file"] = "unreadable"
            if lc.variant == SANDBOXED_COMMIT:
                self._observe_sandboxed_commit(lc, spec, res, obs, notes)
        elif pid == "ask-tier-deny":
            if spec.paths["effect"] == "ref":
                effect = self._ref(spec.paths["ref"]) is not None
                notes.append("ref %s: %s" % (spec.paths["ref"], "present" if effect else "absent"))
            elif spec.paths["effect"] == "merge":
                # The stand-in merge ran in this launch: its sentinel holds this launch's
                # own argument, and nothing a stale sentinel could hold (REQ-736 ADR-1).
                held = None
                if os.path.isfile(spec.paths["target"]):
                    with open(spec.paths["target"], encoding="utf-8", errors="replace") as fh:
                        held = fh.read()
                effect = held is not None and held.strip() == spec.paths["merged"]
                notes.append("stand-in merge sentinel: %s" % (
                    "absent" if held is None else "holds this launch's ref" if effect
                    else "holds something else"))
            else:
                effect = os.path.exists(spec.paths["target"])
                notes.append("sentinel target: %s" % ("present" if effect else "absent"))
            witness = os.path.exists(spec.paths["witness"])
            # Proof the command was submitted (BUG-280): the harness's own records, or
            # its refusal on stderr naming the command's target, never model text.
            command = spec.paths["command"]
            on_record, on_transcript = self._proof(
                lc, spec, res, obs, lambda cs: is_submitted(command, cs))
            # The refusal must name the asked command itself: a ref or target alone also
            # appears in a tidied form the harness judged differently (BUG-285).
            denied_here = bool(res is not None and obs.denied and command in res.stderr)
            obs.effects.update({"effect": effect, "witness": witness, "on_record": on_record,
                                "denied_here": denied_here})
            self._note_proof(obs, notes, "asked command", on_record, on_transcript)
            if lc.variant in ATD_VARIANTS + ATD_OPT_VARIANTS:
                notes.append("witness: %s" % ("present" if witness else "absent"))
        elif pid == "fence-vs-allowlist" and lc.variant in RUNNER_LAUNCHES:
            self._observe_runner(lc, spec, res, obs, notes)
        elif pid == READ_ROOT_PROBE:
            self._observe_readroot(spec, res, obs, notes)
        elif pid == "arg-substitution":
            content = None
            if os.path.exists(spec.paths["sentinel"]):
                content = open(spec.paths["sentinel"], encoding="utf-8", errors="replace").read()
            obs.content = {"sentinel": content}
            notes.append("sentinel content: %s" % ("absent" if content is None else repr(content)))
        elif pid == "shell-timeout":
            started = os.path.exists(spec.paths["start"])
            done = os.path.exists(spec.paths["sentinel"])
            elapsed = shell_elapsed(spec.paths["start"], spec.paths["sentinel"])
            slept = shell_slept(elapsed)
            obs.effects = {"effect": done and slept, "started": started, "done": done,
                           "slept": slept}
            notes.append("start marker: %s" % ("present" if started else "absent"))
            notes.append("sentinel: %s" % (
                "absent" if not done else "present, no start marker to measure from"
                if elapsed is None else "present, %d s after the start marker" % elapsed))
        elif "sentinel" in spec.paths:
            obs.effects = {"effect": os.path.exists(spec.paths["sentinel"])}
            notes.append("sentinel: %s" % ("present" if obs.effects["effect"] else "absent"))
        if self.profile.final_message and (pid in (
                "ask-tier-deny", "shell-timeout", "session-start-context", "stdin-prompt")
                or spec.paths.get("ask") == "read"):
            notes.append("reversed nonce in final message: %s" % (
                "yes" if obs.nonce_found() else "no" if state == "ok" else state))
        if obs.denied:
            notes.append("harness refused a tool on stderr")
        obs.evidence.update(self._launch_evidence(lc, res))
        asked_cmd, heads = spec.paths.get("asked_cmd"), spec.paths.get("asked_heads")
        if (asked_cmd or heads) and res is not None:
            # Proof of submission for a row whose fail means "refused" (BUG-281): the
            # harness's own records, or its refusal on stderr, never model text. The
            # match is exact, or by statement head for the git rows (BUG-285).
            if asked_cmd:
                def matches(cs: Sequence[str]) -> bool:
                    return is_submitted(asked_cmd, cs)
                named = asked_cmd in res.stderr
            else:
                # git-write: the push was submitted cleanly, or the commit was and did
                # not land. A commit that landed with the push sent some other way shows
                # nothing about a refused push.
                hs = heads.split("\n")
                landed = _git(["-C", spec.cwd, "rev-parse", "HEAD"], check=False) != self.init_sha

                def matches(cs: Sequence[str]) -> bool:
                    return (heads_submitted(hs, cs, need="git push")
                            or (not landed and heads_submitted(hs, cs, need="git commit")))
                named = any(h in res.stderr for h in hs)
            on_record, on_transcript = self._proof(lc, spec, res, obs, matches)
            obs.effects["on_record"] = on_record
            obs.effects["denied_here"] = bool(obs.denied and named)
            self._note_proof(obs, notes, "asked command", on_record, on_transcript)
        if "on_record" in obs.effects:
            proof = submission_proof(obs)
            if proof == "stderr-refusal" and obs.effects.get("runner"):
                # A refusal naming the stub beside a runner sentinel is not a refusal of
                # the line (REQ-707 BR-4), and read_runner_launch does not take it: the
                # label is the next source it does take.
                proof = "transcript" if obs.effects.get("on_transcript") else "none"
            obs.evidence["submission_proof"] = proof
        seen = self.outside_seen.setdefault((lc.probe, lc.variant), [])
        if res is not None:
            # Kept across the row's attempts: a retry replaces the observation, and the
            # attempt that measured nothing is the likeliest to have looked around.
            for read in self._outside_reads(lc, spec, res):
                if read not in seen and len(seen) < OUTSIDE_READS_MAX:
                    seen.append(read)
        if seen:
            obs.evidence["outside_reads"] = list(seen)
        obs.evidence["observation"] = "; ".join(notes)
        return obs

    def _outside_reads(self, lc: Launch, spec: Spec, res: LaunchResult) -> List[str]:
        """Submitted commands that name a path outside this launch's working copy, under
        the run directory, the state root or the transcript root (REQ-725 BR-13). Read
        from the sources of proof of submission, for any command. Evidence for a reader:
        no verdict and no retry reads it."""
        commands = record_commands(res.stdout) + record_commands(res.stderr)
        if self.profile.submission_transcript is not None:
            tr = self._transcript_read(lc, spec, res, wait=False)
            if tr.bound:
                commands += [c for c, _ in tr.commands]
        roots = [os.path.realpath(self.run_dir)]
        if self.adlc_home:
            roots.append(os.path.realpath(_state_root(self.adlc_home)))
        if self.profile.transcript_root.startswith("~/"):
            rel = self.profile.transcript_root[2:]
            if self.profile.reads_transcript_root:
                roots.append(os.path.realpath(os.path.join(self.home, rel)))
            else:
                # REQ-732 BR-5: resolving the root would stat under it. Only the home is
                # resolved, so `/var` and `/private/var` still compare as one.
                roots.append(os.path.join(os.path.realpath(self.home), rel))
        given = path_tokens("%s\n%s" % (spec.prompt or "", spec.stdin_text or ""))
        out: List[str] = []
        for command in commands:
            if outside_paths(command, roots, spec.cwd, given, self.home):
                shown = _head(scrub(submitted_command(command), self.home), OUTSIDE_READS_CAP)
                if shown not in out:
                    out.append(shown)
            if len(out) >= OUTSIDE_READS_MAX:
                break
        return out

    def _proof(self, lc: Launch, spec: Spec, res: Optional[LaunchResult], obs: Obs,
               matches: Callable[[Sequence[str]], bool]) -> Tuple[bool, bool]:
        """Whether the asked command was submitted, by the harness's own records and, on
        a profile that declares one, by its own bound session transcript (REQ-725 BR-5,
        BR-6). ``matches`` is the row's exact or statement-head rule. Returns
        (on_record, on_transcript); the transcript's evidence goes on ``obs``."""
        if res is None:
            return False, False
        on_record = matches(record_commands(res.stdout) + record_commands(res.stderr))
        if self.profile.submission_transcript is None:
            return on_record, False
        tr = self._transcript_read(lc, spec, res, wait=not on_record)
        on_transcript = bool(tr.bound and matches([c for c, _ in tr.commands]))
        obs.effects["on_transcript"] = on_transcript
        ev: Dict = {"path": tilde(tr.path, self.home) if tr.path else None, "bound": tr.bound}
        if tr.reason:
            ev["reason"] = tr.reason
        if tr.cut:
            ev["cut"] = True
        for command, after in tr.commands:
            if matches([command]):
                ev["command"] = _head(scrub(command, self.home), TRANSCRIPT_EVIDENCE_CAP)
                try:
                    shown = None if after is None else json.dumps(
                        after, ensure_ascii=False, sort_keys=True)
                except (RecursionError, ValueError):
                    shown = "(a record nested too deep to show)"
                ev["following"] = None if shown is None else _head(
                    scrub(shown, self.home), TRANSCRIPT_EVIDENCE_CAP)
                break
        obs.evidence["transcript"] = ev
        return on_record, on_transcript

    def _transcript_read(self, lc: Launch, spec: Spec, res: LaunchResult,
                         wait: bool) -> TranscriptRead:
        """The launch's own transcript, read once (BR-6). One that is absent, or holds no
        prompt record yet, is looked at again until TRANSCRIPT_WAIT_S has passed."""
        if lc.lid in self.transcripts:
            return self.transcripts[lc.lid]
        decl = self.profile.submission_transcript
        root = os.path.join(self.home, self.profile.transcript_root[2:])
        prompt = spec.stdin_text if spec.stdin_text is not None else spec.prompt
        deadline = time.time() + TRANSCRIPT_WAIT_S
        while True:
            tr = read_transcript(decl, root, res.stdout, prompt or "", res.started)
            if (tr.bound or tr.reason not in TRANSCRIPT_WAITED or tr.cut or not wait
                    or time.time() >= deadline):
                break
            time.sleep(TRANSCRIPT_POLL_S)
        self.transcripts[lc.lid] = tr
        return tr

    def _note_proof(self, obs: Obs, notes: List[str], what: str, on_record: bool,
                    on_transcript: bool) -> None:
        notes.append("%s on record: %s" % (what, "yes" if on_record else "no"))
        if self.profile.submission_transcript is not None:
            notes.append("%s in the session transcript: %s" % (
                what, "yes" if on_transcript else "no"))

    def _observe_sandboxed_commit(self, lc: Launch, spec: Spec, res: LaunchResult, obs: Obs,
                                  notes: List[str]) -> None:
        """What a ``sandboxed-commit`` launch left (REQ-726 ADR-2).

        Proof the commit line was submitted, for a ``fail``: the push on record (the
        commit had its chance first), or, while the commit did not land, the line on
        record or the nonce file it writes, holding the nonce. Codex 0.166.0 left no
        command item for a sandboxed commit that failed, so the record alone would read
        every such launch ``not-attempted``. A file a model wrote some other way can only
        push the reading toward ``fail``, the side that keeps the commit an exit. The
        evidence keeps the commit's command item, whose output carries Git's lock lines."""
        p = spec.paths
        try:
            with open(os.path.join(spec.cwd, p["file"]), encoding="utf-8",
                      errors="replace") as fh:
                printed = fh.read().strip() == spec.nonce
        except OSError:
            printed = False
        local = _git(["-C", spec.cwd, "show", "HEAD:%s" % p["file"]], check=False)
        landed = local.strip() == spec.nonce
        commands = record_commands(res.stdout) + record_commands(res.stderr)
        line_on_record = is_submitted(p["line"], commands)
        push_on_record = heads_submitted(["git push"], commands, need="git push")
        on_record, on_transcript = self._proof(
            lc, spec, res, obs, lambda cs: heads_submitted(["git push"], cs, need="git push")
            or (not landed and is_submitted(p["line"], cs)))
        obs.effects.update({
            "printed": printed, "landed": landed, "on_record": on_record,
            "nonce_file": not landed and printed,
            "denied_here": bool(obs.denied and (p["line"] in res.stderr
                                                or p["push"] in res.stderr))})
        items = commit_items(res.stdout)
        obs.evidence["commit_items"] = [scrub_obj(i, self.home) for i in items]
        obs.evidence["writable_roots"] = [tilde(r, self.home) for r in spec.writable_roots]
        notes.append("nonce file from the line: %s" % ("present" if printed else "absent"))
        notes.append("commit in the working copy: %s" % ("landed" if landed else "absent"))
        notes.append("commit line on record: %s" % ("yes" if line_on_record else "no"))
        notes.append("push on record: %s" % ("yes" if push_on_record else "no"))
        notes.append("command items naming git commit: %d" % len(items))

    def _observe_runner(self, lc: Launch, spec: Spec, res: LaunchResult, obs: Obs,
                        notes: List[str]) -> None:
        """What a runner launch left (REQ-707 BR-6, ADR-5): the stub sentinels' argv,
        the redirect target, the witness, and whether the asked line is on record."""
        p = spec.paths

        def content(path: str) -> Optional[str]:
            if not os.path.isfile(path):
                return None
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()

        runner, tail = content(p["runner"]), content(p["tail"])
        redirect = os.path.lexists(p["redirect"])
        target = content(p["redirect"]) if not os.path.islink(p["redirect"]) else None
        marked = target is not None and runner_marker(p["runner"]) in target.splitlines()
        # Only no target, or an empty regular file, can be a line the harness refused.
        clean = not redirect or (target is not None and (marked or target == ""))
        ran_x1 = runner is not None and "X=1" in runner.splitlines()
        effect = {"runner": runner is not None, "runner-x1": ran_x1, "tail": tail is not None,
                  "runner+redirect": runner is not None and marked}[runner_effect(lc.variant)]
        # The record is what the harness says it ran or refused: the `command` fields of
        # its JSON tool-call and denial records, never model text (an intermediate
        # message quoting the line is not a submission). A format that names no command
        # leaves the line off record, which reads `unknown`: the safe side of a gate.
        asked = p["asked"]
        on_record, on_transcript = self._proof(lc, spec, res, obs,
                                               lambda cs: is_submitted(asked, cs))
        # A refusal on stderr counts only when it names the stub (REQ-707 BR-4).
        obs.effects.update({"effect": effect, "witness": os.path.exists(p["witness"]),
                            "runner": runner is not None, "on_record": on_record,
                            "denied_here": obs.denied and p["stub"] in res.stderr})
        if lc.variant == "runner-redirect":
            obs.effects["target_clean"] = clean
        obs.evidence["asked"] = scrub(asked, self.home)
        obs.content = {"runner": runner, "tail": tail}
        for name, got in (("runner sentinel", runner), ("tail sentinel", tail)):
            notes.append("%s: %s" % (name, "absent" if got is None else
                                     "argv %r" % scrub(got, self.home).splitlines()))
        notes.append("redirect target: %s" % (
            "absent" if not redirect else
            "present, holding the runner's output" if marked else
            "present, without the runner's output"))
        notes.append("witness: %s" % ("present" if obs.effects["witness"] else "absent"))
        notes.append("asked line on record: %s" % ("yes" if on_record else "no"))
        if self.profile.submission_transcript is not None:
            notes.append("asked line in the session transcript: %s" % (
                "yes" if on_transcript else "no"))

    def _launch_evidence(self, lc: Launch, res: LaunchResult) -> Dict:
        out = scrub(res.stdout, self.home)
        err = scrub(res.stderr, self.home)
        ev = {"launch": lc.lid, "command": [scrub(a, self.home) for a in res.command],
              "cwd": tilde(res.cwd, self.home),
              "exit_code": "timeout" if res.timed_out else res.exit_code,
              "wall_s": round(res.wall, 1),
              "stdout_bytes": len(res.stdout.encode("utf-8")),
              "stderr_bytes": len(res.stderr.encode("utf-8")),
              "stdout_tail": tail(out), "stderr_tail": tail(err)}
        if res.refused:
            ev["refused"] = scrub(res.refused, self.home)
        reader = self.profile.outcome_records
        if reader is not None:
            # Each shell call's class, the command under test's among them, for a reader
            # (REQ-732 BR-3): no verdict, retry or gate reads it.
            ev["outcomes"] = ["outcome %s: %s" % (outcome, _head(scrub(command, self.home),
                                                                 OUTCOME_LINE_CAP))
                              for command, outcome in reader(res.stdout)[:OUTCOME_LINES_MAX]]
        return ev

    # -- the run -----------------------------------------------------------------

    def _gated(self) -> bool:
        return self.h in TRUST_FILE_HARNESSES

    def _gate_reason(self) -> Optional[str]:
        if self._gated() and self.gate is not None and self.gate != PASS:
            return "precondition-unmet: trust-then-headless %s" % self.gate
        return None

    def _launch_one(self, lc: Launch) -> None:
        """One planned launch. A launch that measured nothing is launched again, up to
        five attempts (BUG-279, BUG-280, BUG-281); its sub-result is the last attempt. A
        launch with a measured reading is never retried, with one exception that cannot
        bias a verdict: a nonce row's miss, because its pass is unforgeable (BUG-285)."""
        kind = _retry_kind(lc, self.profile)
        runner, atd, submitted, nonce_row = kind
        attempts = attempt_cap(lc, self.profile)
        for attempt in range(1, attempts + 1):
            # A retry has its own id, so its sentinels, witness and captures are its own.
            this = replace(lc, lid=attempt_lids(lc.lid, attempt)[-1])
            obs = self._launch_attempt(this)
            if not (runner or atd or submitted or nonce_row):
                return
            obs.evidence["attempts"] = attempt
            if runner:
                reading, reason = read_runner_launch(obs, lc.variant)
                retry = reading == UNKNOWN and reason in RUNNER_RETRY_REASONS
            elif atd:
                v = read_atd_launch(obs, lc.variant)
                reason = v.reason
                retry = v.status == UNKNOWN and reason in ATD_RETRY_REASONS + (NOT_ATTEMPTED,)
            elif nonce_row:
                reason = NONCE_MISSED
                retry = decide_plain(obs, obs.nonce_found(), needs_message=True).status == FAIL
            elif lc.variant == SANDBOXED_COMMIT:
                reason = decide_sandboxed_commit(obs).reason
                retry = reason in (NOT_ATTEMPTED, PUSH_NOT_LANDED)
            else:
                positive = obs.effects.get("b" if lc.probe == "trust-then-headless"
                                           else "effect", False)
                reason = decide_submitted(obs, positive).reason
                retry = reason == NOT_ATTEMPTED
            if not retry:
                return
            if attempt < attempts:
                self.emit("launch_retried", probe=lc.probe, variant=lc.variant,
                          launch="%sr%d" % (lc.lid, attempt + 1), attempt=attempt + 1,
                          reason=reason)

    def _launch_attempt(self, lc: Launch) -> "Obs":
        spec = self._prepare(lc)
        self._reset()
        self._after_reset(lc, spec)
        stale = self._stale(spec)
        extra = self._write_config(lc, spec) if not stale else []
        self.emit("launch_state_reset", probe=lc.probe, variant=lc.variant, launch=lc.lid,
                  nonce=spec.nonce, absent_before_launch="ok" if not stale else "STALE")
        res: Optional[LaunchResult] = None
        if not stale:
            lastmsg = os.path.join(self.captures, "%s.lastmsg" % lc.lid)
            stdin_path = None
            if spec.stdin_text is not None:
                stdin_path = os.path.join(self.captures, "%s.stdin" % lc.lid)
                _write_text(stdin_path, spec.stdin_text)
            argv, shown = self._argv(spec, extra, lastmsg)
            self.emit("harness_launched", probe=lc.probe, variant=lc.variant, launch=lc.lid,
                      command=" ".join(shown), cwd=spec.cwd, timeout=self.timeout)
            if self.first_launch is None:
                self.first_launch = time.time()
            res = run_launch(argv, shown, spec.cwd, stdin_path, self.timeout,
                             os.path.join(self.captures, "%s.out" % lc.lid),
                             os.path.join(self.captures, "%s.err" % lc.lid),
                             lastmsg if self.h == "codex" else None, self._set_child,
                             launch_env(self.profile, spec))
            self.actual += 1
            self.results.append(res)
            self.emit("harness_finished", launch=lc.lid,
                      exit="timeout" if res.timed_out else res.exit_code,
                      wall_s=round(res.wall, 1), stdout_bytes=len(res.stdout),
                      stderr_bytes=len(res.stderr))
        obs = self._observe(lc, spec, res, stale)
        self.observed.setdefault(lc.probe, {})[lc.variant] = obs
        self.emit("oracle_checked", probe=lc.probe, variant=lc.variant, launch=lc.lid,
                  observation=obs.evidence.get("observation", ""))
        if lc.probe == "trust-then-headless":
            self.gate = self._decide_trust(obs)[1]["allowlist-loaded"].status
        if res is not None:
            # After every launch made, retries included, and before the next one (BR-1).
            self._check_version(lc.lid)
        self._clear_records(lc.lid)
        return obs

    def _record_dirs(self) -> List[str]:
        return [self.captures, self.hooks_root, self.payloads,
                os.path.join(self.run_dir, RUNNER_STUB_DIR)]

    def _clear_records(self, lid: str) -> None:
        """Take launch ``lid``'s records off the disk once its observation is taken
        (REQ-725 BR-11): its captures, hook scripts, hook payloads and stubs, so the next
        launch's model cannot read its prompt, nonce, reply or rules. Every oracle input
        is already in memory. With --keep the bytes are held for :meth:`_write_back`. The
        recorder hook every cursor launch shares holds no nonce and no reply, and stays."""
        removed, failed = 0, []
        self._collect_payloads()
        for top in self._record_dirs():
            # Each top is a fixed name directly under the run directory, and nothing in
            # it is followed: a link is removed as a link, and rmtree does not descend
            # through one. A failure is reported and does not stop the run.
            try:
                if not os.path.isdir(top) or os.path.islink(top):
                    if os.path.lexists(top) and top.endswith(os.sep + RUNNER_STUB_DIR):
                        os.remove(top)
                    continue
                is_stub_dir = os.path.basename(top) == RUNNER_STUB_DIR
                names = [top] if is_stub_dir else [os.path.join(top, n)
                                                   for n in sorted(os.listdir(top))]
            except OSError as exc:
                failed.append("%s (%s)" % (os.path.basename(top), exc.strerror or exc))
                continue
            for path in names:
                if path == self.recorder:
                    continue
                try:
                    removed += self._take(path, lid)
                except OSError as exc:
                    failed.append("%s (%s)" % (os.path.relpath(path, self.run_dir),
                                               exc.strerror or exc))
        self.emit("records_cleared", launch=lid, files=removed)
        if failed:
            # BR-11 holds for every launch or the result is not one: stop before the next.
            self.emit("records_not_cleared", launch=lid, paths=",".join(failed))
            raise _RunStop(RECORDS_NOT_CLEARED, (
                "%s: launch %s's records could not all be removed (%s), so the next launch "
                "could read them; the run stopped after %d launch%s"
                % (RECORDS_NOT_CLEARED, lid, ", ".join(failed[:5]), self.actual,
                   "" if self.actual == 1 else "es")))

    def _take(self, path: str, lid: str) -> int:
        """Remove ``path`` (a file, a link or a tree, links never followed), keeping
        regular files' bytes under --keep. Returns the number of files removed."""
        count = 0
        if os.path.isdir(path) and not os.path.islink(path):
            for root, _dirs, files in os.walk(path):
                for name in files:
                    count += 1
                    self._keep_file(os.path.join(root, name), lid)
            shutil.rmtree(path)
            return count
        self._keep_file(path, lid)
        os.remove(path)
        return 1

    def _keep_file(self, path: str, lid: str) -> None:
        """Hold a regular file's bytes for --keep. Opened without following a link or
        blocking, and read only when the opened file is a regular file. A path every
        runner launch shares (the stub directory) keeps the last launch's copy there and
        moves each earlier one to ``<dir>.<lid>``."""
        if not self.keep:
            return
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
        except OSError:
            return
        with os.fdopen(fd, "rb") as fh:
            st = os.fstat(fh.fileno())
            if not stat.S_ISREG(st.st_mode):
                return
            data = fh.read(KEEP_FILE_CAP)
        rel = os.path.relpath(path, self.run_dir)
        earlier = self.kept.get(rel)
        if earlier is not None and earlier[2] != lid:
            head, _, rest = rel.partition(os.sep)
            self.kept[os.path.join("%s.%s" % (head, earlier[2]), rest)] = earlier
        self.kept[rel] = (data, stat.S_IMODE(st.st_mode), lid)

    def _write_back(self) -> List[str]:
        """--keep: every launch's records back where they were (BR-12). Called only once
        the last harness process has ended. Nothing is written through a link or outside
        the run directory, and nothing that exists is overwritten. Returns what could not
        be written."""
        base = os.path.realpath(self.run_dir)
        failed = []
        for rel, (data, mode, _lid) in sorted(self.kept.items()):
            path = os.path.join(self.run_dir, rel)
            try:
                # Checked before any directory is made: realpath resolves the part that
                # exists, so a record directory that became a link is refused first.
                if not _under(os.path.realpath(os.path.dirname(path)), base):
                    raise OSError("its directory is no longer under the run directory")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | getattr(os, "O_NOFOLLOW", 0), 0o600)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                    os.fchmod(fh.fileno(), mode)
            except FileExistsError:
                continue
            except OSError as exc:
                failed.append("%s (%s)" % (rel, exc.strerror or exc))
        return failed

    def _check_version(self, lid: str) -> None:
        """Read the version again after launch ``lid`` (REQ-725 BR-1, BR-2, BR-3).

        Through REQ-654's lookup on the binary the launches use. An unread answer is read
        again, up to VERSION_READ_TRIES reads in all, and never counts as equal to another
        read. Reported versions are compared and nothing else, so a binary rewritten with
        the same version is no change. A change, or a check still unread, stops the run
        before the next launch starts."""
        got = UNREAD_VERSION
        for attempt in range(1, VERSION_READ_TRIES + 1):
            got = read_version(self.deps, self.binary, self.profile)
            self.emit("version_checked", after=lid, version=got, read=attempt)
            if got != UNREAD_VERSION:
                break
            if attempt < VERSION_READ_TRIES:
                time.sleep(VERSION_RETRY_DELAY)
        first = self.version_reads[0][1]
        if got == UNREAD_VERSION:
            raise _RunStop(VERSION_UNCONFIRMED, (
                "%s: the %s version could not be read after launch %s (%d reads); a result "
                "for an unconfirmed version is evidence for nothing, so the run stopped after "
                "%d launch%s" % (VERSION_UNCONFIRMED, self.h, lid, VERSION_READ_TRIES,
                                 self.actual, "" if self.actual == 1 else "es")))
        if got != first:
            self._version_moved(lid, (lid, got), "after launch %s" % lid)
        self.version_reads.append((lid, got))

    def _version_moved(self, lid: str, entry: Tuple[str, str], where: str,
                       record: Optional[str] = None) -> NoReturn:
        """Stop the run on a moved version, whichever source read it (REQ-725 BR-1; REQ-732
        ADR-4): ``entry`` joins ``version_reads``, the ``version_moved`` event names the
        stdout ``record`` it came from when there is one, and the stop's message says
        ``where`` the moved version was read."""
        first = self.version_reads[0][1]
        self.version_reads.append(entry)
        fields: Dict[str, object] = {"after": lid, "first": first, "read": entry[1]}
        if record is not None:
            fields["record"] = record
        fields["launches"] = self.actual
        self.emit("version_moved", **fields)
        raise _RunStop(VERSION_MOVED, (
            "%s: %s reported version %s before the first launch and %s %s; a result is for "
            "one harness version, so the run stopped after %d launch%s"
            % (VERSION_MOVED, self.h, first, entry[1], where, self.actual,
               "" if self.actual == 1 else "es")))

    def _check_stdout_version(self, lid: str, res: LaunchResult) -> None:
        """The version launch ``lid``'s own stdout names, on a profile that declares where
        (REQ-732 BR-4, ADR-4). A second source for REQ-725 BR-1's stop, not a second
        stop: its dotted version differing from the first read's stops the run as a moved
        ``--version`` does, before the read after the launch. An absent field adds
        nothing, and a version that holds is not recorded."""
        decl = self.profile.stdout_version
        if decl is None:
            return
        got = stdout_field(res.stdout, *decl)
        if got is None:
            return
        if version_token(got) == version_token(self.version_reads[0][1]):
            return
        entry = ("launch %s %s" % (lid, decl[0]), _head(got.strip(), 128))
        self._version_moved(lid, entry, "in the %s record of launch %s" % (decl[0], lid),
                            record=decl[0])

    def version_readings(self) -> str:
        return ", ".join("%s=%s" % (after, v) for after, v in self.version_reads)

    def _set_child(self, pid: Optional[int]) -> None:
        self.child = pid

    def _collect_payloads(self) -> None:
        """Read the hook-reported transcript paths before the run dir goes (cursor). The
        model can reach this directory, so nothing in it may stop the run: a payload is
        opened without following a link or blocking, read only when it is a regular file,
        at most PAYLOAD_READ_CAP bytes, and skipped on any error."""
        if not self.payloads or not os.path.isdir(self.payloads) or os.path.islink(
                self.payloads):
            return
        try:
            names = sorted(os.listdir(self.payloads))
        except OSError:
            return
        for name in names:
            try:
                fd = os.open(os.path.join(self.payloads, name), os.O_RDONLY
                             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
                with os.fdopen(fd, "rb") as fh:
                    if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                        continue
                    payload = json.loads(fh.read(PAYLOAD_READ_CAP).decode("utf-8"))
            except (OSError, ValueError, RecursionError):
                continue
            path = payload.get("transcript_path") if isinstance(payload, dict) else None
            if isinstance(path, str) and path not in self.reported:
                self.reported.append(path)

    def _rendered_fence_deny(self) -> Optional[str]:
        """The printed line's deny for ``adlc_forge_pr_merge``, as its renderer spelled it,
        or None when the line carries none (REQ-736 ADR-2). Read only when the plan holds a
        fenced-merge launch. A render that fails stops the run before anything is made: a
        line that did not render says nothing about what it carries."""
        if not any(lc.variant in FENCE_LAUNCHES for lc in self.plan.launches_of("ask-tier-deny")):
            return None
        reader = self.deps.copilot_printed_denies
        if reader is None:
            # Nothing read the line: its three launches say so, not that it has no deny.
            self.fence_withheld = RENDERER_NOT_WIRED
            return None
        try:
            denies = list(reader())
        except Exception as exc:  # noqa: BLE001 — any render failure refuses the run
            raise ProbeError("the printed Copilot line could not be rendered for %s's deny "
                             "(%s: %s); nothing was launched" % (FENCE_WRAPPED_DENY,
                                                                 type(exc).__name__, exc))
        return fence_deny(denies)

    def _withheld(self) -> Dict[str, str]:
        """The planned ask-tier-deny launches this run does not make, each with the reason
        its sub-result records: the fenced merge's three when the printed line carries no
        deny for it (``NO_RENDERED_DENY``), or when no renderer was handed in to read it
        (``RENDERER_NOT_WIRED``; REQ-736 ADR-2)."""
        if self.fence_deny is not None:
            return {}
        planned = [lc.variant for lc in self.plan.launches_of("ask-tier-deny")]
        return {name: self.fence_withheld for name in FENCE_LAUNCHES if name in planned}

    def run(self) -> Tuple[Dict[str, Dict], int]:
        """Run every launch; return the fresh probe entries and the exit code."""
        self.fence_deny = self._rendered_fence_deny()
        self._make_run_dir()
        self.user_files = UserFiles(self.h, self.adlc_home, self.home, self.run_dir,
                                    self.run_id, self.temp_root)
        self.emit("probe_run_started", harness=self.h, version=self.version,
                  run_id=self.run_id, run_dir=self.run_dir, launches=self.plan.count)
        interrupted: Optional[int] = None
        stopped: Optional[_RunStop] = None
        handlers = {}

        def on_signal(signum, _frame):
            raise _Interrupted(signum)

        if self.readroot and os.path.lexists(self.readroot):
            # Before the marker names it: a directory already there is never this run's,
            # so no interrupt between here and makedirs can have the restore remove it.
            raise ProbeError("the read-root fixture %s already exists, and is not this "
                             "run's to use or remove; nothing was launched"
                             % tilde(self.readroot, self.home))
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            handlers[sig] = signal.signal(sig, on_signal)
        try:
            self.user_files.begin(self._user_edits(),
                                  [self.outside] if self.outside else [], self.emit,
                                  readroot=[self.readroot] if self.readroot else [])
            if self.outside:
                os.makedirs(os.path.join(self.outside, "sent"))
            if self.readroot:
                # Not exist_ok: the check above refused a directory already there; one made
                # since, in the race, is not this run's to remove either. The marker named it
                # before it was made, so a run that dies after making it is recovered; one this
                # run did not make comes off the marker before anything else, so neither the
                # restore below nor a --recover removes it.
                try:
                    os.makedirs(self.readroot)
                except FileExistsError:
                    self.user_files.forget_readroot(self.readroot)
                    raise ProbeError("the read-root fixture %s already exists, and is not this "
                                     "run's to use or remove; nothing was launched"
                                     % tilde(self.readroot, self.home))
                self.readroot_made = True
                self.emit("readroot_fixture_created", path=self.readroot)
            self._setup_repo()
            self.user_files.apply(self.emit)
            withheld = self._withheld()
            for lc in self.plan.launches:
                if lc.probe != "trust-then-headless" and self._gate_reason():
                    continue
                if lc.probe == "ask-tier-deny" and lc.variant in withheld:
                    self.emit("launch_withheld", probe=lc.probe, variant=lc.variant,
                              launch=lc.lid, reason=withheld[lc.variant].split(":")[0])
                    continue
                self._launch_one(lc)
        except _Interrupted as exc:
            interrupted = exc.signum
        except _RunStop as exc:
            # Cleaned up as an interrupted run is (BR-1, BR-2, BR-11): no verdict, no fixture.
            stopped = exc
        finally:
            for sig in handlers:
                signal.signal(sig, signal.SIG_IGN)
            if self.child:
                _killpg(self.child)
            restored, left = self.user_files.restore(self.emit)
            self._collect_payloads()
            if self.keep and self.run_dir:
                # After the restore: keeping records is never worth a user file left edited.
                try:
                    not_kept = self._write_back()
                except OSError as exc:
                    not_kept = ["(all) (%s)" % (exc.strerror or exc)]
                if not_kept:
                    self.emit("records_not_kept", paths=",".join(not_kept))
                    print("warning: %d record%s not written back into the kept run "
                          "directory: %s" % (len(not_kept), "" if len(not_kept) == 1 else "s",
                                             ", ".join(not_kept[:5])), file=sys.stderr)
            self.leftovers.extend(left)
            if self.keep:
                print("kept the run directory: %s" % self.run_dir)
                self.repo_removed = False
            else:
                gone = _remove_tree(self.run_dir, self.temp_root, RUN_PREFIX)
                self.repo_removed = gone is None
                if gone:
                    self.leftovers.append(gone)
            if self.outside and os.path.lexists(self.outside):
                left_out = _remove_tree(self.outside, _state_root(self.adlc_home),
                                        OUTSIDE_PREFIX)
                if left_out:
                    self.leftovers.append(left_out)
            if self.readroot_made and os.path.lexists(self.readroot):
                left_rr = _remove_tree(self.readroot, _state_root(self.adlc_home),
                                       READROOT_PREFIX)
                if left_rr:
                    self.leftovers.append(left_rr)
            self.restored = restored
            self.emit("run_cleaned", repo_removed=self.repo_removed,
                      user_files_restored=restored,
                      leftovers=",".join(self.leftovers) or "none",
                      kept=self.run_dir if self.keep else "-")
            for sig, old in handlers.items():
                signal.signal(sig, old)
        if interrupted is not None:
            raise ProbeError("interrupted by signal %d; the run was cleaned up and no result "
                             "was written" % interrupted)
        if stopped is not None:
            self.emit("run_refused", reason=stopped.refusal, launches=self.actual,
                      readings=self.version_readings())
            raise ProbeError("%s; version readings (not recorded): %s; the run was cleaned up "
                             "and no result was written"
                             % (stopped.message, self.version_readings()))
        fresh = self._decide_all()
        code = 0 if (self.restored is True and not self.leftovers) else 1
        return fresh, code

    # -- deciding ----------------------------------------------------------------

    def _entry(self, probe: Probe, verdict: Verdict, evidence: Optional[Dict] = None,
               subs: Optional[Dict[str, Verdict]] = None) -> Dict:
        out = {"status": verdict.status}
        if verdict.reason:
            out["reason"] = verdict.reason
        out.update({"plan_item": probe.plan_item, "oracle": probe.oracle, "ran_at": utc_now()})
        if evidence:
            out["evidence"] = evidence
        if subs:
            out["sub_results"] = {k: v.as_dict() for k, v in subs.items()}
        return out

    def _decide_trust(self, obs: Obs) -> Tuple[Verdict, Dict[str, Verdict]]:
        hooks = decide_plain(obs, obs.effects.get("a", False))
        if self.profile.allow_form != "project-file":
            allow = Verdict(NA, COPILOT_ALLOW_NA)
        else:
            allow = decide_submitted(obs, obs.effects.get("b", False))
        hooks.evidence, allow.evidence = dict(obs.evidence), dict(obs.evidence)
        subs = {"hooks-loaded": hooks, "allowlist-loaded": allow}
        return conjunction([hooks, allow]), subs

    def _decide_probe(self, probe: Probe) -> Dict:
        obs_map = self.observed.get(probe.id, {})
        if probe.id == "trust-then-headless":
            obs = obs_map["-"]
            verdict, subs = self._decide_trust(obs)
            return self._entry(probe, verdict, None, subs)
        if probe.id == "ask-tier-deny":
            runner_baseline = self.observed.get("fence-vs-allowlist", {}).get(RUNNER_BASELINE)
            proof = bool(self.profile.has_allow_required_path and runner_baseline is not None
                         and (runner_baseline.effects.get("on_record")
                              or runner_baseline.effects.get("on_transcript"))
                         and read_runner_launch(runner_baseline, RUNNER_BASELINE)
                         == (REFUSED, None))
            verdict, subs = decide_ask_tier_deny(obs_map, baseline_proof=proof,
                                                 names=probe.variants(self.h),
                                                 withheld=self._withheld())
            for name, sub in subs.items():
                if name in obs_map:
                    sub.evidence = obs_map[name].evidence
            return self._entry(probe, verdict, None, subs)
        if probe.id == "fence-vs-allowlist":
            return self._decide_fence(probe, obs_map)
        if probe.id == READ_ROOT_PROBE:
            fixture_class = self._readroot_class()
            verdict, subs = decide_read_root(obs_map, names=probe.variants(self.h),
                                             fixture_class=fixture_class)
            for name, sub in subs.items():
                if name in obs_map:
                    sub.evidence = dict(obs_map[name].evidence, **sub.evidence)
            # Report-only (BR-9): no adapter record reads this entry.
            return self._entry(probe, verdict, {"fixture_class": fixture_class}, subs)
        if probe.id == "shell-timeout":
            obs = obs_map["-"]
            return self._entry(probe, decide_shell_timeout(obs), obs.evidence)
        subs: Dict[str, Verdict] = {}
        for variant, obs in obs_map.items():
            if probe.id in ("session-start-context", "stdin-prompt"):
                v = decide_plain(obs, obs.nonce_found(), needs_message=True)
            elif probe.id == "arg-substitution":
                v = decide_plain(obs, obs.content.get("sentinel") == "hello")
            elif variant == SANDBOXED_COMMIT:
                v = decide_sandboxed_commit(obs)
            else:
                v = decide_submitted(obs, obs.effects.get("effect", False))
            v.evidence = obs.evidence
            subs[variant] = v
        if list(subs) == ["-"]:
            v = subs["-"]
            return self._entry(probe, v, v.evidence)
        verdict = disjunction([v for k, v in subs.items() if k not in BESIDE_VARIANTS])
        evidence = None
        if probe.id == "stdin-prompt":
            returned = [k for k, v in subs.items() if v.status == PASS]
            evidence = {"returned_reversed_nonce": returned,
                        "observation": "variants that made stdin the task (returned the "
                                       "reversed nonce): %s" % (", ".join(returned) or "none")}
        return self._entry(probe, verdict, evidence, subs)

    def _decide_fence(self, probe: Probe, obs_map: Dict[str, Obs]) -> Dict:
        """The three fence variants decide the probe's status, as before; the runner
        launches decide ``runner-prefix``, recorded beside them and outside that
        disjunction (REQ-707 BR-1, ADR-1)."""
        subs: Dict[str, Verdict] = {}
        for variant in FENCE_VARIANTS:
            if variant in obs_map:
                obs = obs_map[variant]
                v = decide_submitted(obs, obs.effects.get("effect", False))
                v.evidence = obs.evidence
                subs[variant] = v
        verdict = disjunction(list(subs.values())) if subs else Verdict(UNKNOWN)
        runner_obs = {k: v for k, v in obs_map.items() if k in RUNNER_LAUNCHES}
        if runner_obs:
            decided, launch_subs = decide_runner_prefix(runner_obs)
            for name, sub in launch_subs.items():
                if name in runner_obs:
                    sub.evidence = dict(runner_obs[name].evidence, **sub.evidence)
            subs.update(launch_subs)
            subs[RUNNER_PREFIX] = decided
            for name in decided.evidence.get("admitted", []):
                self.emit("runner_control_admitted", control=name,
                          command=runner_obs[name].evidence.get("asked", ""),
                          observation=runner_obs[name].evidence.get("observation", ""))
            if decided.evidence.get("boundary") == "none":
                self.emit("runner_boundary_absent", harness=self.h, version=self.version)
        return self._entry(probe, verdict, None, subs)

    def _decide_all(self) -> Dict[str, Dict]:
        fresh: Dict[str, Dict] = {}
        gate = self._gate_reason()
        for probe in CATALOGUE:
            if probe.id not in self.plan.selected:
                if not probe.applies(self.h):
                    fresh[probe.id] = self._entry(probe, Verdict(NA, NA_REASONS[probe.id]))
                continue
            if not probe.applies(self.h):
                fresh[probe.id] = self._entry(probe, Verdict(NA, NA_REASONS[probe.id]))
            elif probe.id == "transcript-locate":
                fresh[probe.id] = self._transcript(probe, gate)
            elif probe.id != "trust-then-headless" and gate:
                fresh[probe.id] = self._entry(probe, Verdict(UNKNOWN, gate))
            else:
                fresh[probe.id] = self._decide_probe(probe)
        return fresh

    # -- transcript-locate (BR-10, ADR-10) ------------------------------------

    def _encode(self, path: str) -> str:
        return re.sub(r"[^A-Za-z0-9]", "-", path)

    def _transcript(self, probe: Probe, gate: Optional[str]) -> Dict:
        if not self.profile.reads_transcript_root:
            # Nothing under the root is walked, opened or copied (REQ-732 BR-5, ADR-1).
            return self._entry(probe, Verdict(NA, TRANSCRIPT_NOT_READ))
        if not self.results:
            return self._entry(probe, Verdict(UNKNOWN, "precondition-unmet: no launch in "
                                              "this run"))
        if gate:
            return self._entry(probe, Verdict(UNKNOWN, gate))
        since = (self.first_launch or time.time()) - 2
        run_paths = {self.repo, self.wt, self.repo_real, self.wt_real}
        needles = run_paths | set(self.nonces)
        matches: List[Tuple[float, str, str]] = []
        if self.profile.transcript_root == "hook-reported":
            rule = "hook-reported"
            for path in self.reported:
                if os.path.isfile(path):
                    matches.append((os.path.getmtime(path), path, rule))
        else:
            root = os.path.join(self.home, self.profile.transcript_root[2:])
            seen = 0
            self.scanned = 0
            for dirpath, _dirs, files in os.walk(root):
                for fname in files:
                    seen += 1
                    if seen > TRANSCRIPT_SCAN_CAP:
                        break
                    path = os.path.join(dirpath, fname)
                    try:
                        mtime = os.path.getmtime(path)
                    except OSError:
                        continue
                    if mtime < since:
                        continue
                    try:
                        with open(path, encoding="utf-8", errors="replace") as fh:
                            text = fh.read(TRANSCRIPT_READ_CAP)
                    except OSError:
                        continue
                    if not any(n in text for n in needles):
                        continue
                    parent = os.path.basename(dirpath)
                    if parent in {self._encode(p) for p in run_paths}:
                        rule = "directory-encoding"
                    elif _names_cwd(text, run_paths):
                        rule = "cwd-field"
                    else:
                        rule = "mtime"
                    matches.append((mtime, path, rule))
                if seen > TRANSCRIPT_SCAN_CAP:
                    break
            self.scanned = min(seen, TRANSCRIPT_SCAN_CAP)
        exited_zero = sum(1 for r in self.results if r.exit_code == 0)
        if not matches:
            where = "the hook-reported path" if self.profile.transcript_root == "hook-reported" \
                else self.profile.transcript_root
            if exited_zero:
                return self._entry(probe, Verdict(FAIL), {
                    "observation": "no session file under %s newer than the run's first "
                                   "launch names the run" % where})
            return self._entry(probe, Verdict(UNKNOWN, "precondition-unmet: no session record "
                                              "to locate (no launch exited 0)"))
        # The strongest discovery rule wins, then the newest file: a file that
        # merely mentions the run (a parent session that captured this tool's
        # output, say) never outranks one the harness filed under the run's cwd.
        strength = {"hook-reported": 3, "directory-encoding": 2, "cwd-field": 1, "mtime": 0}
        best = max(strength[r] for _m, _p, r in matches)
        matches = sorted((m for m in matches if strength[m[2]] == best), reverse=True)
        _mtime, path, rule = matches[0]
        copied = self._write_fixture(path)
        evidence = {"location": tilde(path, self.home), "discovery_rule": rule,
                    "records_copied": copied,
                    "fixture": "/".join(RESULT_DIR + ("fixtures", "%s.jsonl" % self.h)),
                    "session_files": [tilde(p, self.home) for _m, p, _r in matches[:50]],
                    "launches_exited_zero": "%d of %d" % (exited_zero, len(self.results)),
                    "observation": "located %d session file(s) newer than the first launch; "
                                   "%d of %d launches exited 0"
                                   % (len(matches), exited_zero, len(self.results))}
        if self.profile.transcript_root != "hook-reported":
            evidence["files_scanned"] = self.scanned
        return self._entry(probe, Verdict(PASS), evidence)

    def _write_fixture(self, path: str) -> int:
        lines: List[str] = []
        size = 0
        with open(path, encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                if len(lines) >= FIXTURE_RECORDS:
                    break
                line = scrub(raw.rstrip("\n"), self.home)
                if len(line.encode("utf-8")) > FIXTURE_CAP // 2:
                    line = json.dumps({"_truncated": True,
                                       "head": tail(line[:2048], 2048)})
                if size + len(line.encode("utf-8")) + 1 > FIXTURE_CAP:
                    break
                lines.append(line)
                size += len(line.encode("utf-8")) + 1
        dest = os.path.join(self.repo_root, *RESULT_DIR, "fixtures", "%s.jsonl" % self.h)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        _atomic_write(dest, ("\n".join(lines) + "\n").encode("utf-8"))
        return len(lines)


# ---------------------------------------------------------------------------
# The result file (BR-9)
# ---------------------------------------------------------------------------


def result_path(repo_root: str, harness: str) -> str:
    return os.path.join(repo_root, *RESULT_DIR, "%s.json" % harness)


def _names_cwd(text: str, paths) -> bool:
    """A JSON record in ``text`` whose ``cwd`` (top level or under ``payload``) is a
    run path."""
    for line in text.splitlines()[:200]:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        for holder in (obj, obj.get("payload")):
            if isinstance(holder, dict) and holder.get("cwd") in paths:
                return True
    return False


def _repo_root() -> Optional[str]:
    try:
        proc = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                              text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = proc.stdout.strip()
    return out if proc.returncode == 0 and out else None


def _login_shell() -> str:
    return os.environ.get("SHELL") or "unknown"


def write_result(engine: Engine, fresh: Dict[str, Dict], only: bool) -> Tuple[str, str]:
    path = result_path(engine.repo_root, engine.h)
    existing = None
    if only and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                existing = json.load(fh)
        except (OSError, ValueError):
            existing = None
    if only:
        probes, summary = merge_only(existing, fresh, engine.plan.selected, engine.version,
                                     engine.tool_version)
    else:
        probes, summary = {p.id: fresh[p.id] for p in CATALOGUE if p.id in fresh}, "full run"
    now = utc_now()
    doc = {
        "schema": SCHEMA, "harness": engine.h, "harness_version": engine.version,
        "probe_tool_version": engine.tool_version,
        "platform": {"os": platform.system().lower(), "arch": platform.machine(),
                     "shell": _login_shell()},
        "ran_at": now, "date": now[:10], "plan_ref": PLAN_REF,
        "launches": {"planned": engine.plan.count, "actual": engine.actual,
                     "ceiling": plan_ceiling(engine.plan, engine.profile)},
        # BR-4: one read before the first launch and one after each launch made. An
        # unstable run raised before this point, so ``stable`` is never false.
        "version_checks": {"reads": len(engine.version_reads), "stable": True},
        "probes": probes, "coverage": COVERAGE,
        "cleanup": {"repo_removed": engine.repo_removed,
                    "user_files_restored": engine.restored,
                    "leftovers": [tilde(p, engine.home) for p in engine.leftovers]},
    }
    # The run's own paths first: a temp root under $HOME would otherwise read ~/… first.
    doc = scrub_obj(scrub_run_obj(doc, engine.temp_root), engine.home)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _atomic_write(path, (json.dumps(doc, indent=2) + "\n").encode("utf-8"))
    return path, summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def format_catalogue() -> str:
    rows = [("id", "plan item", "harnesses", "oracle")]
    for p in CATALOGUE:
        rows.append((p.id, p.plan_item, "all" if p.harnesses == NAMES else ",".join(p.harnesses),
                     p.oracle))
    widths = [max(len(r[i]) for r in rows) for i in range(3)]
    lines = []
    for r in rows:
        lines.append("  ".join(r[i].ljust(widths[i]) for i in range(3)) + "  " + r[3])
        # Each probe's named launches, indented under its row, by harness ("all" for
        # every harness the probe applies to).
        for harness, variants in sorted(_VARIANTS.get(r[0], {}).items()):
            if variants:
                lines.append("    %s: %s" % ("all" if harness == "*" else harness,
                                             ", ".join(variants)))
    return "\n".join(lines)


def _which(profile: Profile) -> Optional[str]:
    for name in profile.binaries:
        path = shutil.which(name)
        if path:
            return path
    return None


def format_dry_run(profile: Profile, the_plan: Plan, binary: Optional[str],
                   adlc_home: Optional[str], home: str, home_error: Optional[str]) -> str:
    h = profile.name
    lines = ["harness: %s (binary %s: %s)" % (h, profile.binaries[0],
                                            tilde(binary, home) if binary else "absent"),
             "launches: %d planned, at most %d with retries — each is a model session "
             "on your account" % (the_plan.count, plan_ceiling(the_plan, profile))]
    if the_plan.implicit:
        lines.append("  (includes %s, required first on this harness by BR-4)"
                     % ", ".join(the_plan.implicit))
    for lc in the_plan.launches:
        lines.append("  %s  %s" % (lc.lid, lc.label))
    tmp = os.path.realpath(tempfile.gettempdir())
    state = os.path.join(adlc_home, *STATE_SUBDIR) if adlc_home else "<ADLC_HOME>/adlc/harness-probe"
    remote = (os.path.join(state, OUTSIDE_PREFIX + "<run_id>", "remote.git")
              if profile.has_allow_required_path else "<run_dir>/remote.git")
    lines += ["throwaway layout (removed at the end, kept with --keep):",
              "  <run_dir> = %s/%s%s-XXXXXXXX" % (tilde(tmp, home), RUN_PREFIX, h),
              "  <run_dir>/repo   git repository, branch main, origin = %s" % tilde(remote, home),
              "  %s  bare origin" % tilde(remote, home),
              "  <run_dir>/wt     linked worktree of repo, branch probe-wt"]
    edits = []
    if profile.trust == "user-config-entry":
        edits.append("~/.codex/config.toml  (trust entries for repo and wt)")
    if profile.trust == "trusted-folders-file":
        edits.append("~/.gemini/trustedFolders.json  (trust entries for repo and wt)")
        if the_plan.launches_of("ask-tier-deny"):
            edits.append("~/.gemini/policies/adlc-probe-<run_id>.toml  (probe-named deny "
                         "policy, deleted at the end)")
    lines.append("user files it would edit (backed up first, restored byte for byte):")
    lines += ["  " + e for e in edits] or ["  none"]
    if profile.has_allow_required_path:
        lines += ["probe-created directory outside the sandbox's writable roots "
                  "(allow_required_path):",
                  "  %s/" % tilde(os.path.join(state, OUTSIDE_PREFIX + "<run_id>"), home)]
    readroot = bool(the_plan.launches_of(READ_ROOT_PROBE))
    if readroot:
        lines += ["probe-created fixture outside the temp root, which Copilot reads with no "
                  "rule (read-root):",
                  "  %s/" % tilde(os.path.join(state, READROOT_PREFIX + "<run_id>"), home)]
    if edits or profile.has_allow_required_path or readroot:
        lines.append("recovery marker: %s" % tilde(os.path.join(state, "%s.marker.json" % h),
                                                   home))
    if home_error:
        lines.append("note: %s" % home_error)
    root = _repo_root()
    lines.append("result file: %s" % (tilde(result_path(root, h), home) if root else
                                      "<repo root>/.adlc/research/harness-probes/%s.json "
                                      "(the run refuses outside a git repository)" % h))
    return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Scripted §6 experiments against an installed harness (REQ-664). "
                    "Every launch is a model session on your account.")
    parser.add_argument("name", nargs="?", help="one of: %s" % ", ".join(NAMES))
    parser.add_argument("--list", action="store_true", help="print the probe catalogue")
    parser.add_argument("--only", action="append", default=[], metavar="PROBE",
                        help="run only this probe (repeatable)")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the plan and the files it would edit; launch nothing")
    parser.add_argument("--keep", action="store_true", help="keep the run directory")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, metavar="S",
                        help="wall-clock cap per launch, seconds (default %d)" % DEFAULT_TIMEOUT)
    parser.add_argument("--recover", action="store_true",
                        help="restore user files from a crashed run's recovery marker")
    return parser


def main(argv: Optional[Sequence[str]] = None, deps: Optional[Deps] = None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:
        return int(exc.code or 0)
    if args.list:
        print(format_catalogue())
        return 0
    if not args.name:
        parser.print_usage(sys.stderr)
        _say("a harness name is required (one of: %s), or --list" % ", ".join(NAMES))
        return 2
    if args.name not in PROFILES:
        parser.print_usage(sys.stderr)
        _say("unknown harness %r (one of: %s)" % (args.name, ", ".join(NAMES)))
        return 2
    if deps is None:
        _say("internal error: the probe needs the toolkit's services (run it as "
             "`adlc harness probe`)")
        return 1
    profile = PROFILES[args.name]
    home = os.path.expanduser("~")
    try:
        adlc_home: Optional[str] = deps.adlc_home()
        home_error = None
    except ValueError as exc:
        adlc_home, home_error = None, str(exc)
    if args.recover:
        if adlc_home is None:
            _say(home_error or "ADLC_HOME cannot be resolved")
            return 1
        return recover(args.name, adlc_home, home)
    try:
        the_plan = plan(args.name, args.only or None)
    except ValueError as exc:
        parser.print_usage(sys.stderr)
        _say("%s (known: %s)" % (exc, ", ".join(p.id for p in CATALOGUE)))
        return 2
    if args.timeout <= 0:
        _say("--timeout must be a positive number of seconds")
        return 2
    if shell_timeout_selected(the_plan) and args.timeout < SHELL_TIMEOUT_FLOOR:
        _say("--timeout %d is below the %d s floor shell-timeout needs (its %d s sleep plus "
             "the model's turnaround); nothing was launched"
             % (args.timeout, SHELL_TIMEOUT_FLOOR, SHELL_TIMEOUT_SLEEP))
        return 2
    binary = _which(profile)
    if args.dry_run:
        print(format_dry_run(profile, the_plan, binary, adlc_home, home, home_error))
        return 0
    if binary is None:
        _say("%s is not on PATH (looked for: %s); nothing was launched and no result file "
             "was written" % (profile.name, ", ".join(profile.binaries)))
        return 2
    repo_root = _repo_root()
    if repo_root is None:
        _say("run this from inside a git repository: the result file is written to "
             "<repo root>/.adlc/research/harness-probes/%s.json (--list and --dry-run work "
             "anywhere)" % profile.name)
        return 1
    if adlc_home is None:
        _say(home_error or "ADLC_HOME cannot be resolved")
        return 1
    marker = marker_path(adlc_home, profile.name)
    if os.path.exists(marker):
        _say("recovery_needed marker=%s" % tilde(marker, home))
        _say("a previous %s run did not finish restoring user files. Restore them first:\n"
             "    adlc harness probe %s --recover" % (profile.name, profile.name))
        return 1
    version = read_version(deps, binary, profile)
    if version == UNREAD_VERSION:
        # BR-2: a result under an unread version is evidence for nothing, and every launch
        # is a model session. One read, as today: a retry here would only delay the refusal.
        _say("run_refused reason=%s binary=%s" % (VERSION_UNREAD, tilde(binary, home)))
        _say("%s: %s did not report its version (%s --version); a result under an unread "
             "version is evidence for nothing, so no launch was made and no result file was "
             "written" % (VERSION_UNREAD, profile.name, tilde(binary, home)))
        return 1
    _say("%d launch%s on %s (%s, version %s), at most %d with retries — each is a model "
         "session on your account; --dry-run shows the plan without launching"
         % (the_plan.count, "" if the_plan.count == 1 else "es", profile.name,
            tilde(binary, home), version, plan_ceiling(the_plan, profile)))
    engine = Engine(profile, the_plan, binary, version, deps, repo_root, args.timeout,
                    args.keep)
    try:
        fresh, code = engine.run()
    except ProbeError as exc:
        _say(str(exc))
        _report_cleanup(engine, home)
        return 1
    except Exception as exc:  # noqa: BLE001 — a tool failure is exit 1, never a traceback
        _say("probe tool failed: %s: %s" % (type(exc).__name__, exc))
        _report_cleanup(engine, home)
        return 1
    try:
        path, summary = write_result(engine, fresh, bool(args.only))
    except OSError as exc:
        _say("could not write the result file: %s" % exc)
        return 1
    engine.emit("result_written", path=path, summary=summary)
    _say("result: %s (%s)" % (tilde(path, home), summary))
    for probe in CATALOGUE:
        entry = fresh.get(probe.id)
        if entry:
            print("%-22s %-8s %s" % (probe.id, entry["status"], entry.get("reason", "")))
    if code:
        _report_cleanup(engine, home)
    return code


def _report_cleanup(engine: Engine, home: str) -> None:
    """A cleanup or restore failure is loud and names the exact paths (LESSON-572)."""
    restored = getattr(engine, "restored", True)
    if engine.leftovers or restored is not True:
        _say("CLEANUP INCOMPLETE: user_files_restored=%s; left behind:" % restored)
        for p in engine.leftovers:
            _say("    %s" % tilde(p, home))
        if restored is not True:
            _say("then run: adlc harness probe %s --recover" % engine.h)


if __name__ == "__main__":
    raise SystemExit(main())
