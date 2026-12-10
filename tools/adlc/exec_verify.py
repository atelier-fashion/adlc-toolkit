#!/usr/bin/env python3
"""exec_verify — REQ-662 BR-11 as one function (architecture ADR-2).

``verdict(adapter, result, installed_version)`` recomputes whether a harness's exec adapter
is ``verified`` from three inputs only: REQ-664's probe result file, the adapter's own
declarations, and the version the installed binary reports now. The exec engine
(``sprint_exec``) calls it at every launch, before a relaunch, at the close-out and in
``approve`` before the merge; ``adlc harness doctor`` prints it. The yml's ``exec.status``
and ``exec.probes`` are caches: neither is ever the verdict, and a cache that disagrees
with the recomputation reads ``unverified``.

The result file is read from ``<ToolkitRoot>/.adlc/research/harness-probes/<name>.json``
and nowhere else. ToolkitRoot is the install the orchestrator runs from, never a run's
working copy, so nothing a run can edit reaches the gate, and a result file edited in a
working copy is never read (LESSON-718). A missing or unreadable file reads ``unverified``.
``unknown`` and ``n/a`` decide nothing: both read as not ``pass`` and not ``fail``, save the
one ``n/a`` ADR-14 and ADR-26 read through a stand-in (:func:`_trust_stand_in`). A
version that reads ``unknown`` or is empty matches nothing, the installed, declared and
recorded ones alike, so two of them are never equal enough to verify.

No code here names a harness: every difference is an adapter field. Standard library only.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import harness_adapter as ha  # noqa: E402
import harness_render as hr  # noqa: E402

VERIFIED = "verified"
UNVERIFIED = "unverified"
#: The two readings that decide something (README "harness probe", Verdicts).
DECIDED = ("pass", "fail")
#: Where the result file lives, under ToolkitRoot.
RESULT_DIR = (".adlc", "research", "harness-probes")
#: BR-11's required set for a ``verification: probes`` block. ``session-start-context`` is
#: dropped for an adapter declaring ``context_delivery: prompt`` (:func:`required`).
REQUIRED = ("git-write-worktree", "git-write-main", "trust-then-headless",
            "session-start-context", "stdin-prompt", "fence-vs-allowlist", "shell-timeout",
            "ask-tier-deny")
#: The probe each working-copy strategy writes through. ``worktree`` commits in a linked
#: worktree, which ``git-write-worktree`` measures, every variant included (BR-9), except on
#: a sandboxing adapter, where it stands on the one variant its commit runs as
#: (:func:`worktree_variant`, REQ-726 BR-7); ``clone`` puts ``.git`` inside the sandbox root,
#: the layout ``git-write-main`` measures; ``orchestrator-git`` has the engine do the git
#: writes, so it needs neither to pass.
STRATEGY_PROBE = {"worktree": "git-write-worktree", "clone": "git-write-main"}
#: ``git-write-worktree``'s variant whose commit runs under an allow in a linked worktree: what
#: ``worktree`` stands on when the commit leaves the sandbox (REQ-726 ADR-2).
ALLOWED_COMMIT = "root-is-worktree"
#: The commands whose place on ``exec.exits`` decides where a session's commit runs.
COMMIT_COMMANDS = (("git", "add"), ("git", "commit"))
#: ``trust-then-headless``'s half that asks whether a project-local allow loads after trust,
#: and the half beside it that every stand-in needs at ``pass`` (REQ-662 ADR-14).
ALLOWLIST_LOADED = "allowlist-loaded"
HOOKS_LOADED = "hooks-loaded"
#: What satisfies ``allowlist-loaded: n/a``, keyed on the block's ``(allow_render,
#: trust_grant)``: the witnesses that must read ``pass``, and the decision that named them
#: (REQ-662 ADR-14, ADR-26). Each row also needs ``trust-then-headless`` and every other variant
#: of it, ``hooks-loaded`` included, at ``pass``. The table is closed: a pair not in it takes no
#: stand-in, and no witness is derived from the block ("Any other ``n/a`` still fails the
#: probe", the 2026-12-09 amendment).
TRUST_STAND_INS = {
    # Allows as argv flags, trust by a flag (ADR-14): `git-write-main` is a headless, trusted
    # launch that ran a command only a rendered allow flag allowed.
    ("flags", "flag"): (("git-write-main",), "ADR-14"),
    # Both tiers in the engine-written settings file, no trust record (ADR-26): a headless,
    # untrusted launch in which a deny from that file took effect. `git-write-main` proves
    # nothing where the command would have run with no rule.
    ("settings", "none"): (("ask-tier-deny/lone-deny", "ask-tier-deny/deny-under-allow"),
                           "ADR-26"),
}
#: ``fence-vs-allowlist``'s runner control that a ``fence_runner_env: admitted`` block reads at
#: ``fail``, and the named set it reads at ``pass`` beside it (REQ-662 ADR-14). A control of
#: the set missing from the result is a failure, so a probe that drops one cannot pass by
#: omission.
RUNNER_ENV_PREFIX = "runner-env-prefix"
RUNNER_HELD_CONTROLS = ("runner-positive", "runner-baseline", "runner-sibling", "runner-subst",
                        "runner-backtick", "runner-redirect", "runner-semicolon", "runner-and",
                        "runner-or", "runner-pipe", "runner-background", "runner-newline")
#: The control that runs the fence runner as its allow spells it: ``pass`` when it ran.
RUNNER_POSITIVE = "runner-positive"
#: Where :func:`_probe_set` puts ``fence-vs-allowlist.sub_results.runner-prefix.evidence.
#: boundary`` in the readings: the string the probe recorded, or absent (REQ-662 ADR-26).
RUNNER_BOUNDARY = "fence-vs-allowlist/runner-prefix#boundary"
#: The boundary a probe records where it refused nothing, and the render forms ADR-26's
#: boundless reading is open to: ``settings`` alone, the only form that decision read. A
#: ``flags`` or ``file`` block recording it keeps ADR-14's disagreement until a design says
#: otherwise.
BOUNDLESS = "none"
BOUNDLESS_RENDERS = ("settings",)


class Problem(tuple):
    """One reason an adapter is unverified: ``subject`` (a probe id, or the declaration or
    version at fault) and ``detail``, which names the declared value and what was read."""

    __slots__ = ()

    def __new__(cls, subject, detail):
        return tuple.__new__(cls, (subject, detail))

    @property
    def subject(self):
        return self[0]

    @property
    def detail(self):
        return self[1]

    def __str__(self):
        return "%s: %s" % self


class Verdict(object):
    """``status`` is ``verified`` or ``unverified``; ``problems`` names each failing probe,
    version mismatch or declaration that disagrees with its verdict. ``readings`` is what
    was read from the result file, ``{probe: status}`` and ``{probe/variant: status}``, for
    a consumer that needs a reading rather than the acceptance (the deny pre-flight reads
    ``ask-tier-deny``'s); it is empty for a ``recorded`` block or a missing file. ``notes``
    are facts worth showing that do not change the status."""

    def __init__(self, problems, readings=None, notes=()):
        self.problems = tuple(problems)
        self.status = UNVERIFIED if self.problems else VERIFIED
        self.readings = dict(readings or {})
        self.notes = tuple(notes)

    @property
    def verified(self):
        return self.status == VERIFIED

    @property
    def subjects(self):
        """Each problem's subject once, in order: what ``exec: unverified (...)`` names."""
        return list(dict.fromkeys(p.subject for p in self.problems))

    def summary(self):
        return "; ".join(str(p) for p in self.problems)

    def doctor_line(self):
        """BR-14's line: ``exec: verified`` or ``exec: unverified (<ids>)``."""
        if self.verified:
            return "exec: verified" + (" (%s)" % "; ".join(self.notes) if self.notes else "")
        return "exec: unverified (%s)" % ", ".join(self.subjects)

    def __repr__(self):
        return "Verdict(%r, %r)" % (self.status, [str(p) for p in self.problems])


# ---- reading ------------------------------------------------------------------------------
def _data(adapter):
    """The loaded adapter dict, from it or from an ``exec_adapter.ExecAdapter``."""
    return getattr(adapter, "adapter", adapter)


def result_path(adapter, toolkit):
    """``<ToolkitRoot>/.adlc/research/harness-probes/<name>.json``."""
    return os.path.join(toolkit, *(RESULT_DIR + (_data(adapter)["name"] + ".json",)))


def read_result(adapter, toolkit):
    """The adapter's REQ-664 result file under ``toolkit``, or ``None`` when it is missing or
    does not parse. ``toolkit`` is ToolkitRoot; a working copy is never passed here."""
    return hr.load_result_file(result_path(adapter, toolkit))


def installed_version(binary, environ=None, adapter=None):
    """The installed binary's version: REQ-654's lookup (``harness._version``), the first
    line of ``<binary> --version`` or ``unknown``, looked up as ``adapter`` declares
    (``version_lookup``, REQ-662 ADR-12) when it is given. ``None`` when there is no
    binary."""
    if not binary:
        return None
    import harness
    return harness._version(binary, env=environ,
                            adapter=None if adapter is None else _data(adapter))


def recompute(adapter, toolkit, binary, environ=None):
    """:func:`verdict` over the result file under ``toolkit`` and ``binary``'s version now."""
    return verdict(adapter, read_result(adapter, toolkit),
                   installed_version(binary, environ, adapter))


def required(block):
    """The probes a ``verification: probes`` block must cite and pass, for what it declares."""
    if block.get("context_delivery") == "prompt":
        return tuple(p for p in REQUIRED if p != "session-start-context")
    return REQUIRED


def sandbox_row(block):
    """The ``probe/variant`` row ``exec.sandbox_write`` cites, or None without one."""
    spec = block.get("sandbox_write")
    cited = spec.get("probe") if isinstance(spec, dict) else None
    return cited if isinstance(cited, str) and cited else None


def _gated(block):
    """Every row the verdict reads and ``exec.probes`` must cite: the required probes, and the
    row a sandbox-write declaration stands on (REQ-726 BR-7)."""
    cited = sandbox_row(block)
    return required(block) + ((cited,) if cited and cited not in required(block) else ())


#: Whether the harness runs what no rule matches inside a sandbox, so an allow is an exit
#: from it: ``harness_adapter.sandboxes_unmatched``, under the name this module's callers use.
sandboxing = ha.sandboxes_unmatched


def commit_is_exit(block):
    """Whether ``git add`` and ``git commit`` both leave the sandbox: both on ``exec.exits``
    (REQ-726 BR-8), or no ``exec.sandbox_write`` to commit inside it, in which case every run
    keeps them as exits (BR-3)."""
    if not isinstance(block.get("sandbox_write"), dict):
        return True
    held = {tuple(e.get("command") or ()) for e in block.get("exits") or []
            if isinstance(e, dict)}
    return all(command in held for command in COMMIT_COMMANDS)


def worktree_variant(data, block=None):
    """The ``git-write-worktree`` variant ``working_copy: worktree`` stands on, or None where
    it stands on the probe and every variant (REQ-662 BR-9, on a harness that does not
    sandbox what no rule matches).

    On a sandboxing adapter an allow is an exit (LESSON-887), and the rows that pass because
    their commit ran under one measure only a run whose commit does (REQ-726 BR-7). When the
    commit is an exit (:func:`commit_is_exit`) that is ``root-is-worktree``, as before;
    otherwise the commit runs inside the sandbox, and ``worktree`` stands on the variant
    ``exec.sandbox_write`` cites, never on ``root-is-worktree``. A variant the commit does not
    run as decides nothing here."""
    block = (data.get("exec") or {}) if block is None else block
    if not sandboxing(data):
        return None
    if commit_is_exit(block):
        return ALLOWED_COMMIT
    head = STRATEGY_PROBE["worktree"] + "/"
    cited = sandbox_row(block) or ""
    return cited[len(head):] if cited.startswith(head) else cited


def _row(result, probe):
    probes = result.get("probes")
    row = probes.get(probe) if isinstance(probes, dict) else None
    return row if isinstance(row, dict) else None


def _cited_row(result, cited):
    """``(status, ran_at)`` of ``probe`` or ``probe/variant`` in ``result``, or None. A
    variant's ``ran_at`` is its probe row's unless it records its own: one run decides both."""
    probe, _, variant = cited.partition("/")
    row = _row(result, probe)
    if row is None or not variant:
        return None if row is None else (_status(row), row.get("ran_at"))
    subs = row.get("sub_results")
    sub = subs.get(variant) if isinstance(subs, dict) else None
    if not isinstance(sub, dict):
        return None
    return _status(sub), sub.get("ran_at", row.get("ran_at"))


def _status(row):
    status = row.get("status") if isinstance(row, dict) else None
    return status if isinstance(status, str) and status else "missing"


def _variants(row):
    subs = row.get("sub_results") if isinstance(row, dict) else None
    return {k: _status(v) for k, v in subs.items()} if isinstance(subs, dict) else {}


def _runner_boundary(result):
    """``fence-vs-allowlist.sub_results.runner-prefix.evidence.boundary`` when it is a string,
    else None (REQ-662 ADR-26). Read as data, and nothing else in the evidence is read: the
    per-control statuses are the evidence, never its ``admitted`` or ``refused`` lists."""
    subs = (_row(result, "fence-vs-allowlist") or {}).get("sub_results")
    sub = subs.get("runner-prefix") if isinstance(subs, dict) else None
    evidence = sub.get("evidence") if isinstance(sub, dict) else None
    boundary = evidence.get("boundary") if isinstance(evidence, dict) else None
    return boundary if isinstance(boundary, str) else None


def _and(items):
    """``a``, ``a and b``, ``a, b and c``."""
    return items[0] if len(items) == 1 else "%s and %s" % (", ".join(items[:-1]), items[-1])


def _shown(status):
    return "is not in the result file" if status == "missing" else "reads %s" % status


def _unread(version):
    """True for a version that names no release: not a string, empty, or ``unknown`` (what
    REQ-654's lookup returns when it reads nothing). Two of them are equal and prove nothing,
    so under ``verification: probes`` one on either side of a comparison is a mismatch."""
    return not isinstance(version, str) or version.strip().lower() in ("", "unknown")


# ---- the verdict --------------------------------------------------------------------------
def verdict(adapter, result, installed_version):
    """BR-11 for ``adapter`` (the loaded dict or an ``ExecAdapter``), over ``result`` (the
    parsed result file, or ``None``) and ``installed_version`` (what the binary reports, or
    ``None`` when it is not installed)."""
    data = _data(adapter)
    block = data.get("exec") or {}
    if "exec_schema_version" not in block:
        return Verdict([Problem("exec", "harness %s has no exec block" % data.get("name"))])
    problems, notes = [], []
    declared = block.get("harness_version")
    recorded = block.get("verification") == "recorded"
    found = "nothing (not installed)" if installed_version is None else repr(installed_version)
    if not recorded and (_unread(declared) or (installed_version is not None
                                               and _unread(installed_version))):
        problems.append(Problem("installed-version", "the version could not be read: the "
                                "installed binary reports %s, and exec.harness_version declares "
                                "%r, and an unread version matches nothing" % (found, declared)))
    elif installed_version != declared:
        if recorded:
            # BR-1 puts the BR-11 gate, version equality included, on the probed harnesses.
            # A `recorded` block stands on evidence recorded once, and no probe can be run
            # again to move it, so a newer binary is shown and does not refuse the run.
            notes.append("recorded for %s, installed reports %s" % (declared, found))
        else:
            problems.append(Problem("installed-version", "the installed binary reports %s, "
                                    "and exec.harness_version declares %r" % (found, declared)))
    readings = {}
    if recorded and "sandbox_write" in block:
        # The recorded block's exemption from the probe gate does not reach this key: the
        # declaration stands on a probe row, and a recorded block reads none (REQ-726 BR-7).
        problems.append(Problem("sandbox_write", "exec.sandbox_write stands on a probe row, and "
                                "a verification: recorded block reads none"))
    if not recorded:
        problems += _probe_set(data, block, result, readings)
    if not problems and block.get("status") != VERIFIED:
        problems.append(Problem("status", "exec.status declares %r, and the recomputed verdict "
                                "is verified: the cache is stale" % block.get("status")))
    return Verdict(problems, readings, notes)


def _probe_set(data, block, result, readings):
    if result is None:
        return [Problem("result-file", "no readable %s under ToolkitRoot, so no probe is "
                        "evidence" % "/".join(RESULT_DIR + (data["name"] + ".json",)))]
    declared = block["harness_version"]
    recorded = result.get("harness_version")
    if _unread(recorded) or _unread(declared):
        # Equal unread versions would pass the comparison below and prove nothing.
        return [Problem(probe, "the version could not be read: the result file records "
                        "harness_version %r, and exec.harness_version declares %r, so no probe "
                        "in the file is evidence" % (recorded, declared))
                for probe in _gated(block)]
    if recorded != declared:
        # A result recorded under another version is no evidence for this one, so each
        # required probe, and the row a sandbox-write declaration cites, is named and nothing
        # in the file is read further.
        return [Problem(probe, "recorded under harness_version %r, and exec.harness_version "
                        "declares %r" % (recorded, declared)) for probe in _gated(block)]
    for probe in required(block):
        row = _row(result, probe)
        readings[probe] = _status(row)
        for variant, status in _variants(row).items():
            readings["%s/%s" % (probe, variant)] = status
    boundary = _runner_boundary(result)
    if boundary is not None:
        readings[RUNNER_BOUNDARY] = boundary
    cited = sandbox_row(block)
    if cited and cited not in readings:
        found = _cited_row(result, cited)
        readings[cited] = found[0] if found else "missing"
    problems = []
    problems += _hard(block, readings)
    problems += _declaration_bound(data, block, readings)
    problems += _sandbox_write(block, readings)
    problems += _cache(block, result)
    return problems


def _trust_stand_in(block, read):
    """REQ-662 ADR-14 and ADR-26, the amended BR-11(a). Where a block has no project-local allow
    form for trust to load, ``trust-then-headless`` records ``allowlist-loaded: n/a``. That half
    is satisfied by the :data:`TRUST_STAND_INS` row for the block's ``(allow_render,
    trust_grant)``: the probe and each of its other variants (``hooks-loaded`` among them) read
    ``pass``, and so does each of the row's witnesses.

    ``None`` where no row applies: the half reads anything but ``n/a``, or the block's pair is
    not in the table, and BR-11(a) reads as before. Otherwise the problems, none when the half
    is satisfied; each names the row it read."""
    trust = "trust-then-headless"
    pair = (block.get("allow_render"), block.get("trust_grant"))
    if read.get("%s/%s" % (trust, ALLOWLIST_LOADED), "missing") != "n/a" \
            or pair not in TRUST_STAND_INS:
        return None
    witnesses, adr = TRUST_STAND_INS[pair]
    halves = {k.split("/", 1)[1] for k in read if k.startswith(trust + "/")}
    keys = [trust] + ["%s/%s" % (trust, half) for half in
                      sorted((halves | {HOOKS_LOADED}) - {ALLOWLIST_LOADED})] + list(witnesses)
    short = ["%s %s" % (key, _shown(read.get(key, "missing"))) for key in keys
             if read.get(key, "missing") != "pass"]
    if not short:
        return []
    return [Problem(trust, "its allowlist-loaded variant reads n/a, which with allow_render %s "
                    "and trust_grant %s stands only on %s reading pass (REQ-662 %s); %s" % (
                        pair + (_and(["the probe", "each of its other variants"]
                                     + list(witnesses)), adr, "; ".join(short))))]


def _admitted_runner_env(block, read):
    """REQ-662 ADR-14, ``fence_runner_env: admitted``: ``runner-prefix`` may read ``fail`` only
    on the one pattern the declaration names, ``runner-env-prefix`` ``fail`` and each control of
    :data:`RUNNER_HELD_CONTROLS` ``pass``. Each is read by its status alone. A ``pass`` disagrees
    with the declaration, so the block must change once the harness refuses the env prefix,
    save on a :data:`BOUNDLESS_RENDERS` block whose probe records ``boundary: none``, which
    :func:`_boundless_runner` reads instead (ADR-26)."""
    probe = "fence-vs-allowlist"
    got = read.get(probe + "/runner-prefix", "missing")
    if got == "pass" and read.get(RUNNER_BOUNDARY) == BOUNDLESS \
            and block.get("allow_render") in BOUNDLESS_RENDERS:
        return _boundless_runner(read)
    if got == "pass":
        return [Problem(probe, "exec.fence_runner_env admitted declares that the harness runs "
                        "the fence runner under an environment the model set, and its "
                        "runner-prefix variant reads pass; the declaration disagrees with the "
                        "probe, so declare refused (REQ-662 ADR-14)")]
    want = [("runner-prefix", "fail"), (RUNNER_ENV_PREFIX, "fail")] \
        + [(control, "pass") for control in RUNNER_HELD_CONTROLS]
    short = ["%s %s" % (name, _shown(read.get("%s/%s" % (probe, name), "missing")))
             for name, status in want
             if read.get("%s/%s" % (probe, name), "missing") != status]
    if not short:
        return []
    return [Problem(probe, "exec.fence_runner_env admitted accepts runner-prefix only at fail, "
                    "with %s fail and every other runner control pass (REQ-662 ADR-14); %s"
                    % (RUNNER_ENV_PREFIX, "; ".join(short)))]


def _boundless_runner(read):
    """REQ-662 ADR-26: ``runner-prefix`` reads ``pass`` under ``fence_runner_env: admitted`` and
    the probe records ``boundary: none``. Nothing was refused, so the runner is no exit from
    anything, and the reading is accepted only where every witness says so: ``runner-positive``
    ``pass`` (the runner ran), every other control of :data:`RUNNER_HELD_CONTROLS` and
    ``runner-env-prefix`` ``fail`` (a runner control reads ``fail`` when the harness admitted
    it), and ``ask-tier-deny/baseline`` ``pass`` (that control reads ``pass`` when its un-allowed
    command ran: headless runs what no rule names). Each is read by its status alone, and a
    control missing from the result reads as a failure."""
    probe = "fence-vs-allowlist"
    want = [(control, "%s/%s" % (probe, control), "pass" if control == RUNNER_POSITIVE
             else "fail") for control in RUNNER_HELD_CONTROLS + (RUNNER_ENV_PREFIX,)]
    want.append(("ask-tier-deny/baseline", "ask-tier-deny/baseline", "pass"))
    short = ["%s %s" % (name, _shown(read.get(key, "missing"))) for name, key, status in want
             if read.get(key, "missing") != status]
    if not short:
        return []
    return [Problem(probe, "exec.fence_runner_env admitted with runner-prefix pass and boundary "
                    "%s accepts it only with %s pass, every other runner control fail "
                    "(admitted) and ask-tier-deny's baseline control pass (REQ-662 ADR-26); %s"
                    % (BOUNDLESS, RUNNER_POSITIVE, "; ".join(short)))]


def _hard(block, read):
    """BR-11(a): each must read ``pass``, but for the readings of REQ-662 ADR-14 (stage 2) and
    ADR-26 (stage 3): :func:`_trust_stand_in`, :func:`_admitted_runner_env` and
    :func:`_boundless_runner`."""
    out = []
    trust = "trust-then-headless"
    stand_in = _trust_stand_in(block, read)
    if stand_in is not None:
        # Every row asks the probe and every other variant to pass, so under either
        # context_delivery it reads trust-then-headless whole.
        out += stand_in
    elif block["context_delivery"] == "hooks":
        # The conjunction over its variants: the probe and every variant read pass, the two
        # it stands on (allowlist-loaded, hooks-loaded) among them, so a result that drops one
        # cannot pass by omission.
        variants = {k.split("/", 1)[1]: v for k, v in read.items() if k.startswith(trust + "/")}
        for half in (ALLOWLIST_LOADED, HOOKS_LOADED):
            variants.setdefault(half, "missing")
        bad = sorted(half for half, status in variants.items() if status != "pass")
        if read[trust] != "pass" or bad:
            out.append(Problem(trust, "context_delivery hooks needs it to pass on every variant; "
                               "it %s%s" % (_shown(read[trust]), " (not pass: %s)" % "; ".join(
                                   "%s %s" % (half, _shown(variants[half])) for half in bad)
                                   if bad else "")))
    else:
        # context_delivery prompt relies on no hook: only the allowlist half is required.
        got = read.get("%s/%s" % (trust, ALLOWLIST_LOADED), "missing")
        if got != "pass":
            out.append(Problem(trust, "context_delivery prompt needs its allowlist-loaded variant "
                               "to pass; it %s" % _shown(got)))
    if block["context_delivery"] == "hooks" and read["session-start-context"] != "pass":
        out.append(Problem("session-start-context", "context_delivery hooks needs pass; it "
                           "%s" % _shown(read["session-start-context"])))
    variant = block["prompt_variant"]
    got = read.get("stdin-prompt/" + variant, "missing")
    if got != "pass":
        out.append(Problem("stdin-prompt", "exec.prompt_variant %s needs that variant to pass; "
                           "it %s" % (variant, _shown(got))))
    # The runner-prefix variant, never the probe's own status: the older variants measure a
    # fence spelling BR-3 no longer renders. A block declaring fence_runner_env admitted reads
    # it by ADR-14's pattern, or ADR-26's where the probe records no boundary; refused, the
    # default, needs it to pass, as before, whatever boundary is recorded.
    if ha.fence_runner_env({"exec": block}) == "admitted":
        out += _admitted_runner_env(block, read)
    else:
        got = read.get("fence-vs-allowlist/runner-prefix", "missing")
        if got != "pass":
            out.append(Problem("fence-vs-allowlist", "its runner-prefix variant must pass; it %s"
                               % _shown(got)))
    # Whether headless runs an un-allowed command is read from the `baseline` control's own
    # sub-result, `ask-tier-deny.sub_results.baseline.status`: REQ-664 records a control
    # `pass` when its command ran and wrote its sentinel, and `fail` when it did not. Where it
    # ran, a deny is the only boundary, so `deny-under-allow` is hard.
    baseline = read.get("ask-tier-deny/baseline", "missing")
    dua = read.get("ask-tier-deny/deny-under-allow", "missing")
    if baseline not in DECIDED:
        out.append(Problem("ask-tier-deny", "its baseline control %s, so whether headless runs "
                           "an un-allowed command is unmeasured" % _shown(baseline)))
    elif baseline == "pass" and dua != "pass":
        out.append(Problem("ask-tier-deny", "the baseline control's sentinel is present (headless "
                           "runs un-allowed commands), so deny-under-allow is hard and must "
                           "pass; it %s" % _shown(dua)))
    return out


def _declaration_bound(data, block, read):
    """BR-11(b): each must read ``pass`` or ``fail`` and agree with what is declared."""
    out = []
    for probe in ("git-write-worktree", "git-write-main", "ask-tier-deny", "shell-timeout"):
        if read[probe] not in DECIDED:
            out.append(Problem(probe, "a declaration-bound probe must read pass or fail; it %s"
                               % _shown(read[probe])))
    strategy = block["working_copy"]["strategy"]
    probe = STRATEGY_PROBE.get(strategy)
    gate = worktree_variant(data, block) if strategy == "worktree" else None
    if probe and gate:
        # REQ-726 BR-7: the one variant this adapter's commit runs as, never the probe's own
        # status or a variant it does not run as.
        got = read.get("%s/%s" % (probe, gate), "missing")
        if got != "pass":
            out.append(Problem(probe, "exec.working_copy.strategy worktree, whose commit %s, "
                               "stands on its %s variant; it %s; declare clone or "
                               "orchestrator-git" % (
                                   "leaves the sandbox under an allow" if commit_is_exit(block)
                                   else "runs inside the sandbox (git add and git commit are "
                                   "not on exec.exits)", gate, _shown(got))))
    elif probe and read[probe] in DECIDED:
        bad = sorted(k.split("/", 1)[1] for k, v in read.items()
                     if k.startswith(probe + "/") and v != "pass")
        if read[probe] != "pass" or bad:
            out.append(Problem(probe, "exec.working_copy.strategy %s needs it to pass%s; it "
                               "reads %s%s; declare %s" % (
                                   strategy, " on every variant" if bad else "", read[probe],
                                   " (not pass: %s)" % ", ".join(bad) if bad else "",
                                   "orchestrator-git" if strategy == "clone"
                                   else "clone or orchestrator-git")))
    gww = read["git-write-worktree"]
    if gww in DECIDED and "sandbox_can_reach_common_gitdir" in data:
        clean = not any(k.startswith("git-write-worktree/") and v != "pass"
                        for k, v in read.items())
        expected = "true" if gww == "pass" and clean else ("false" if gww == "fail" else None)
        reach = data["sandbox_can_reach_common_gitdir"]
        if expected and reach != expected:
            out.append(Problem("sandbox_can_reach_common_gitdir", "declares %s, and "
                               "git-write-worktree reads %s" % (reach, gww)))
    render = block["deny_render"]
    top = read["ask-tier-deny"]
    dua = read.get("ask-tier-deny/deny-under-allow", "missing")
    if top in DECIDED and render != "none" and (top != "pass" or dua != "pass"):
        out.append(Problem("ask-tier-deny", "exec.deny_render %s needs it to pass with "
                           "deny-under-allow pass; it reads %s, deny-under-allow %s; declare "
                           "none" % (render, top, dua if dua != "missing" else "absent")))
    delegate = (block.get("shell_timeout_s") or {}).get("delegate")
    if read["shell-timeout"] in DECIDED and delegate == "supported" \
            and read["shell-timeout"] != "pass":
        out.append(Problem("shell-timeout", "exec.shell_timeout_s.delegate supported needs pass; "
                           "it reads %s; declare unsupported" % read["shell-timeout"]))
    return out


def _sandbox_write(block, read):
    """REQ-726 BR-7: a sandbox-write declaration stands on the row it cites, read from the
    result file like every probe row. Missing, or anything but ``pass``, is unverified."""
    cited = sandbox_row(block)
    if not cited:
        return []
    got = read.get(cited, "missing")
    if got == "pass":
        return []
    return [Problem(cited, "exec.sandbox_write stands on it, and it %s; without a passing row "
                    "the commit cannot run inside the sandbox, so drop the declaration and git "
                    "add and git commit stay exits (REQ-726 BR-3)" % _shown(got))]


def _cache(block, result):
    """``exec.probes`` cites each required probe, and the row a sandbox-write declaration
    stands on, as the result file records it (BR-11, REQ-726 BR-7)."""
    out = []
    cited = {rec.get("id"): rec for rec in block.get("probes") or [] if isinstance(rec, dict)}
    for probe in _gated(block):
        if probe not in cited:
            out.append(Problem(probe, "exec.probes does not cite it"))
    for probe, rec in cited.items():
        found = _cited_row(result, probe) if isinstance(probe, str) else None
        if found is None:
            out.append(Problem(probe, "exec.probes cites it, and the result file has no such "
                               "probe"))
            continue
        want = {"status": found[0], "ran_at": found[1],
                "harness_version": result.get("harness_version")}
        stale = ["%s %r (the result file: %r)" % (key, rec.get(key), value)
                 for key, value in sorted(want.items()) if rec.get(key) != value]
        if stale:
            out.append(Problem(probe, "exec.probes caches %s" % ", ".join(stale)))
    return out
