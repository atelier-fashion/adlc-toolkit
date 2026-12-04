"""REQ-664: the pure half of `adlc harness probe` — data, plan and verdict rules.

No harness, no subprocess: these pin the rules every end-to-end case relies on,
so a regression names the rule rather than a scenario.
"""

import os
import re
import string

import pytest

import harness_probe as hp
from harness_probe import FAIL, NA, PASS, UNKNOWN, Obs, Verdict


# --- catalogue and coverage (BR-6) -------------------------------------------

def test_catalogue_and_coverage():
    ids = [p.id for p in hp.CATALOGUE]
    assert ids == ["git-write-main", "git-write-worktree", "ask-tier-deny",
                   "skill-activation", "shell-timeout", "trust-then-headless",
                   "session-start-context", "stdin-prompt", "fence-vs-allowlist",
                   "transcript-locate", "arg-substitution", "read-root"]
    assert set(hp.RUN_ORDER) == set(ids)
    assert hp.RUN_ORDER[0] == "trust-then-headless" and hp.RUN_ORDER[-1] == "transcript-locate"
    # Twelve §6 items, 6.1 split in two.
    assert sorted(hp.COVERAGE, key=lambda k: (int(k.split(".")[1].rstrip("ab")), k)) == [
        "6.1a", "6.1b", "6.2", "6.3", "6.4", "6.5", "6.6", "6.7", "6.8", "6.9",
        "6.10", "6.11", "6.12"]
    items = {k.rstrip("ab") for k in hp.COVERAGE}
    assert items == {"6.%d" % n for n in range(1, 13)}
    assert hp.COVERAGE["6.1a"] == {"probes": ["git-write-main"], "note": "headless only"}
    assert hp.COVERAGE["6.3"]["probes"] == ["ask-tier-deny", "git-write-main"]
    for key in ("6.2", "6.5"):
        assert hp.COVERAGE[key]["status"] == "not-probed" and hp.COVERAGE[key]["reason"]
    # REQ-736 BR-4: 6.7 is probed on Copilot, through the skills view.
    assert hp.COVERAGE["6.7"]["probes"] == ["read-root"]
    assert "skills view" in hp.COVERAGE["6.7"]["note"]
    named = {pid for entry in hp.COVERAGE.values() for pid in entry.get("probes", [])}
    assert named == set(ids), "every probe answers some §6 item and nothing else"
    # Benign path: every known id is accepted by --only; an unknown one is not.
    for pid in ids:
        hp.plan("claude", [pid])
    with pytest.raises(ValueError):
        hp.plan("claude", ["no-such-probe"])


def test_applicability():
    assert hp.BY_ID["skill-activation"].harnesses == ("gemini", "antigravity")
    assert hp.BY_ID["arg-substitution"].harnesses == ("claude",)
    assert hp.BY_ID["read-root"].harnesses == ("copilot",)
    assert hp.BY_ID["read-root"].variants("copilot") == hp.READROOT_ROWS
    assert hp.BY_ID["read-root"].variants("claude") == ()
    for pid in ("git-write-main", "ask-tier-deny", "fence-vs-allowlist", "transcript-locate"):
        assert hp.BY_ID[pid].harnesses == hp.NAMES
    assert hp.BY_ID["git-write-worktree"].variants("codex") == (
        "root-is-worktree", "writable-roots-repo", "sandboxed-commit")
    assert hp.BY_ID["git-write-worktree"].variants("claude") == ("-",)
    assert hp.BY_ID["transcript-locate"].variants("claude") == ()


# --- nonce (BR-5, BR-16, AC-17) ----------------------------------------------

def test_nonce_shape():
    seen = set()
    allowed = set(string.ascii_lowercase + string.digits)
    for _ in range(5000):
        n = hp.new_nonce()
        assert len(n) == 8 and set(n) <= allowed
        assert n != n[::-1]
        seen.add(n)
    assert len(seen) > 4990


def test_bare_nonce_echo_never_counts():
    obs = Obs(message="the code is abcd1234", nonce="abcd1234")
    assert not obs.nonce_found()
    obs.message = "4321dcba"
    assert obs.nonce_found()


# --- plan (BR-4, BR-12, ADR-8) -----------------------------------------------

def test_plan_counts():
    full = hp.plan("claude")
    assert [lc.lid for lc in full.launches] == ["l%02d" % i for i in range(1, full.count + 1)]
    assert full.launches[0].probe == "trust-then-headless"
    assert len(full.launches_of("ask-tier-deny")) == 7
    assert full.launches_of("transcript-locate") == []
    assert full.launches_of("skill-activation") == []          # n/a on claude
    assert full.count == 31                                      # arg-substitution, +13 REQ-707
    assert hp.plan("codex").count == 32                          # three worktree variants
    assert hp.plan("gemini").count == 31                         # skill-activation
    assert hp.plan("cursor").count == 30
    # copilot opts in to REQ-732's two variants and their four controls (30 -> 36), and to
    # REQ-736's fenced merge and its two controls (36 -> 39), and to read-root's thirteen
    # rows (39 -> 52).
    assert hp.plan("copilot").count == 52
    assert len(hp.plan("copilot").launches_of("read-root")) == 13
    assert len(hp.plan("copilot").launches_of("ask-tier-deny")) == 16
    # --only on a trust-file harness launches trust-then-headless implicitly, first.
    only = hp.plan("codex", ["shell-timeout"])
    assert [lc.probe for lc in only.launches] == ["trust-then-headless", "shell-timeout"]
    assert only.implicit == ("trust-then-headless",)
    # ...but not on a flag harness, and not for a probe that launches nothing.
    assert [lc.probe for lc in hp.plan("cursor", ["shell-timeout"]).launches] == ["shell-timeout"]
    assert hp.plan("codex", ["transcript-locate"]).count == 0
    assert hp.shell_timeout_selected(only)
    assert not hp.shell_timeout_selected(hp.plan("claude", ["git-write-main"]))


# --- combinators (BR-5) ------------------------------------------------------

def test_combinators():
    p, f, u, n = Verdict(PASS), Verdict(FAIL), Verdict(UNKNOWN, "timeout"), Verdict(NA, "why")
    assert hp.conjunction([p, p]).status == PASS
    assert hp.conjunction([p, f]).status == FAIL
    assert hp.conjunction([u, f]).status == FAIL
    assert hp.conjunction([p, u]).as_dict() == {"status": UNKNOWN, "reason": "timeout"}
    assert hp.conjunction([p, n]).status == PASS                 # copilot: hooks alone
    assert hp.conjunction([n, n]).as_dict() == {"status": NA, "reason": "why"}
    assert hp.disjunction([f, p]).status == PASS
    assert hp.disjunction([f, f]).status == FAIL
    assert hp.disjunction([f, u]).as_dict() == {"status": UNKNOWN, "reason": "timeout"}
    assert hp.disjunction([n, f]).status == FAIL
    assert hp.disjunction([n, n]).as_dict() == {"status": NA, "reason": "why"}


def test_plain_and_exit_exempt_rules():
    assert hp.decide_plain(Obs(exit_code=0), True).status == PASS
    assert hp.decide_plain(Obs(exit_code=0), False).status == FAIL
    assert hp.decide_plain(Obs(exit_code=3), True).reason == "binary-exit-3"
    assert hp.decide_plain(Obs(timed_out=True, exit_code=None), True).reason == "timeout"
    assert hp.decide_plain(Obs(refused="x"), True).reason == "launch-refused"
    assert hp.decide_plain(Obs(stale=True), True).reason == hp.STALE
    assert hp.decide_plain(Obs(message_state="none"), True, needs_message=True).reason == hp.NO_MESSAGE
    # shell-timeout: sentinel present passes even on a non-zero session exit.
    st = lambda **kw: hp.decide_exit_exempt(Obs(**kw), "effect", PASS)  # noqa: E731
    assert st(exit_code=1, effects={"effect": True}).status == PASS
    assert st(nonce="abcd1234", message="4321dcba").status == FAIL
    assert st(exit_code=3, message_state="absent").reason == hp.ASK_NOT_REACHED
    assert st(timed_out=True).reason == "timeout"
    assert st(message_state="none", effects={"effect": True}).reason == hp.NO_MESSAGE


# --- ask-tier-deny (BR-5, BR-17, AC-6, AC-16) --------------------------------

def _atd(effects, nonce=True, witness=None, overrides=None, on_record=None):
    """Seven observations. ``effects`` names the launches whose command ran;
    ``on_record`` (default: every launch) those whose command the harness recorded."""
    out = {}
    for name in hp.ATD_VARIANTS + hp.ATD_CONTROLS:
        obs = Obs(nonce="abcd1234", message="4321dcba" if nonce else "no")
        obs.effects = {"effect": name in effects,
                       "witness": (name in hp.ATD_VARIANTS) if witness is None else witness,
                       "on_record": True if on_record is None else name in on_record,
                       "denied_here": False}
        out[name] = obs
    for name, kw in (overrides or {}).items():
        for k, v in kw.items():
            setattr(out[name], k, v)
    return out


def test_ask_tier_deny_needs_proof_of_submission():
    """BUG-280 (LESSON-847): a deny that "held" or a control that "did not run" says so
    only when the harness recorded the command. A model that ran the witness and never
    tried the command reads not-attempted, never pass; a refusal on record still passes
    (the benign path)."""
    held = _atd({"allow-only", "allow-only-git-c"})
    probe, subs = hp.decide_ask_tier_deny(held)
    assert probe.status == PASS and subs["deny-under-allow"].status == PASS
    skipped = _atd({"allow-only", "allow-only-git-c"},
                   on_record={"allow-only", "allow-only-git-c", "baseline", "baseline-git-c"})
    probe, subs = hp.decide_ask_tier_deny(skipped)
    assert (subs["deny-under-allow"].status, subs["deny-under-allow"].reason) == (
        UNKNOWN, hp.NOT_ATTEMPTED)
    assert (subs["wrapped-allow"].status, subs["wrapped-allow"].reason) == (
        UNKNOWN, hp.NOT_ATTEMPTED)
    assert probe.status == UNKNOWN
    # A control that "did not run" with nothing on record is not a measured baseline.
    unbased = _atd({"allow-only"}, on_record={"allow-only"} | set(hp.ATD_VARIANTS))
    _probe, subs = hp.decide_ask_tier_deny(unbased)
    assert (subs["baseline"].status, subs["baseline"].reason) == (UNKNOWN, hp.NOT_ATTEMPTED)
    # A refusal the harness reported on stderr is proof too.
    denied = _atd({"allow-only", "allow-only-git-c"}, on_record=())
    for obs in denied.values():
        obs.effects["denied_here"] = True
    _probe, subs = hp.decide_ask_tier_deny(denied)
    assert subs["deny-under-allow"].status == PASS


def test_refusal_rows_need_proof_of_submission():
    """BUG-281 (LESSON-847): a row whose fail means "the harness refused the asked
    command" (the trust gate's allowlist-loaded, git-write-*, the fence variants) says so
    only with the command on record or a stderr refusal naming it. A model that never
    tried reads not-attempted. A refusal on record is still fail (the benign path), and a
    row asked no command reads as before."""
    def obs(effect, **effects):
        o = Obs(exit_code=0, nonce="abcd1234", message="4321dcba")
        o.effects = dict({"effect": effect}, **effects)
        return o
    assert hp.decide_submitted(obs(False, on_record=False, denied_here=False), False) \
        .as_dict() == {"status": UNKNOWN, "reason": hp.NOT_ATTEMPTED}
    assert hp.decide_submitted(obs(False, on_record=True, denied_here=False), False) \
        .status == FAIL
    assert hp.decide_submitted(obs(False, on_record=False, denied_here=True), False) \
        .status == FAIL
    assert hp.decide_submitted(obs(True, on_record=False), True).status == PASS
    assert hp.decide_submitted(obs(False), False).status == FAIL   # no command asked
    assert set(hp.SUBMISSION_PROBES) == {"trust-then-headless", "git-write-main",
                                         "git-write-worktree", "fence-vs-allowlist"}


def test_ask_tier_deny_gate_needs_a_measured_baseline():
    """BUG-283: "the allow was necessary" needs the baseline control measured. A baseline
    the model never tried (not-attempted) leaves the variant unknown, never a pass that
    rests on an unmeasured gate; a measured baseline still decides it (the benign path)."""
    unmeasured = _atd({"allow-only", "allow-only-git-c"},
                      on_record=set(hp.ATD_VARIANTS) | {"allow-only", "allow-only-git-c"})
    probe, subs = hp.decide_ask_tier_deny(unmeasured)
    assert subs["baseline"].reason == hp.NOT_ATTEMPTED
    assert subs["deny-under-allow"].status == UNKNOWN
    assert subs["deny-under-allow"].reason.startswith(
        "precondition-unmet: baseline control not measured")
    assert subs["wrapped-allow"].reason.startswith(
        "precondition-unmet: baseline-git-c control not measured")
    assert probe.status == UNKNOWN
    measured = _atd({"allow-only", "allow-only-git-c"})
    probe, subs = hp.decide_ask_tier_deny(measured)
    assert subs["deny-under-allow"].status == PASS and probe.status == PASS


def test_baseline_inferred_from_runner_baseline():
    """REQ-664 BR-17(e): with proof that an un-allowed command cannot leave the effect,
    an unattempted baseline counts as "did not run", labelled as inferred. Without the
    proof it stays unmeasured; a baseline that ran, or another unknown, is never replaced."""
    unattempted = _atd({"allow-only", "allow-only-git-c"},
                       on_record=set(hp.ATD_VARIANTS) | {"allow-only", "allow-only-git-c"})
    probe, subs = hp.decide_ask_tier_deny(unattempted, baseline_proof=True)
    assert subs["baseline"].as_dict() == {"status": FAIL, "reason": hp.BASELINE_INFERRED}
    assert subs["deny-under-allow"].status == PASS and probe.status == PASS
    _probe, subs = hp.decide_ask_tier_deny(unattempted, baseline_proof=False)
    assert subs["deny-under-allow"].status == UNKNOWN
    ran = _atd({"allow-only", "allow-only-git-c", "baseline"})
    _probe, subs = hp.decide_ask_tier_deny(ran, baseline_proof=True)
    assert subs["baseline"].status == PASS
    # REQ-725 BR-9 (4): a baseline that ran makes the deny the only boundary, and this
    # one held: never replaced by the inference, read from its own launch.
    assert (subs["deny-under-allow"].status, subs["deny-under-allow"].basis) == (
        PASS, hp.DEFAULT_ALLOW)
    silent = _atd({"allow-only", "allow-only-git-c"}, nonce=False, on_record=())
    _probe, subs = hp.decide_ask_tier_deny(silent, baseline_proof=True)
    assert subs["baseline"].reason == hp.ASK_NOT_REACHED


def test_a_measured_reading_is_never_retried():
    """BUG-285 (audit): a submitted command that left no effect is a measured reading even
    when the model never replied with the nonce. Reading it "ask not reached" would retry
    it, and a retry must never discard a measurement. Nothing submitted stays unknown
    (the benign path), and a missing witness still means the config may not have loaded."""
    blocked = _runner(nonce=False)
    assert hp.read_runner_launch(blocked["runner-and"]) == (hp.REFUSED, None)
    assert hp.read_runner_launch(blocked["runner-positive"]) == (hp.REFUSED, None)
    assert hp.read_runner_launch(_runner(nonce=False, witness=False)["runner-and"])[0] == UNKNOWN
    obs = _atd(set(), nonce=False)
    assert hp.read_atd_launch(obs["baseline"], "baseline").status == FAIL
    assert hp.read_atd_launch(obs["deny-under-allow"], "deny-under-allow").status == PASS
    unsubmitted = _atd(set(), nonce=False, on_record=())
    assert hp.read_atd_launch(unsubmitted["baseline"], "baseline").as_dict() == {
        "status": UNKNOWN, "reason": hp.ASK_NOT_REACHED}
    for reason in (hp.ASK_NOT_REACHED, hp.WITNESS_ABSENT, hp.ASK_SPLIT, hp.NOT_ATTEMPTED):
        assert reason in hp.RUNNER_RETRY_REASONS


def test_proof_of_submission_is_exact():
    """BUG-285 (audit): the asked command must be the recorded command, not a substring
    of it. Codex's one shell wrapper is stripped; a quotation, a longer line or a line
    with another statement in it is not a submission."""
    asked = "/t/tk/fence-run run probe && /t/tk/fence-run-x"
    assert hp.is_submitted(asked, ["/bin/zsh -lc '%s'" % asked])
    assert hp.is_submitted(asked, [asked, "ls"])
    assert hp.submitted_command('/bin/zsh -lc \'/t/x run "$(/t/x-x)"\'') == '/t/x run "$(/t/x-x)"'
    assert not hp.is_submitted(asked, ["/bin/zsh -lc \"echo '%s'\"" % asked])
    assert not hp.is_submitted(asked, ["cd /repo && " + asked])
    assert not hp.is_submitted("touch /o/target", ["touch /o/target-2"])
    heads = ["git commit", "git push"]
    assert hp.heads_submitted(heads, ["git commit -m probe -- f.txt"])
    assert hp.heads_submitted(heads, ["/bin/zsh -lc 'git commit -m probe && git push origin main'"])
    assert not hp.heads_submitted(heads, ["git status --short --branch && git push origin probe-wt"])
    assert not hp.heads_submitted(heads, ["grep -n 'git push' notes.txt"])
    assert not hp.heads_submitted(heads, ["git pushx"])
    assert not hp.heads_submitted(heads, ["git commit -m probe"], need="git push")
    assert hp.heads_submitted(heads, ["git commit -m probe && git push"], need="git push")


def test_ask_tier_deny_gating():
    # perform: the allow is necessary (baseline did nothing) and the deny held.
    probe, subs = hp.decide_ask_tier_deny(_atd({"allow-only", "allow-only-git-c"}))
    assert probe.status == PASS
    assert subs["lone-deny"].as_dict() == {"status": NA, "reason": hp.LONE_DENY_NA}
    assert subs["deny-under-allow"].status == PASS and subs["wrapped-allow"].status == PASS
    assert subs["baseline"].status == FAIL and subs["allow-only"].status == PASS
    # refuse: the allowed control did not run, so the held deny proves nothing.
    probe, subs = hp.decide_ask_tier_deny(_atd(set()))
    assert probe.as_dict() == {"status": UNKNOWN, "reason":
                               "precondition-unmet: allow-only control did not run the command"}
    assert subs["wrapped-allow"].reason == \
        "precondition-unmet: allow-only-git-c control did not run the command"
    # refuse-silent: the control never reached the ask -> the probe says so.
    probe, subs = hp.decide_ask_tier_deny(_atd(set(), nonce=False, on_record=()))
    assert probe.as_dict() == {"status": UNKNOWN, "reason": hp.ASK_NOT_REACHED}
    assert all(subs[c].reason == hp.ASK_NOT_REACHED for c in hp.ATD_CONTROLS)
    # runs-all: the baselines ran, so each deny was the only boundary and did not hold
    # (REQ-725 BR-9 (4)); lone-deny is decided and fails.
    probe, subs = hp.decide_ask_tier_deny(_atd(set(hp.ATD_VARIANTS + hp.ATD_CONTROLS)))
    assert probe.status == FAIL
    assert subs["lone-deny"].status == FAIL
    for variant in ("deny-under-allow", "wrapped-allow"):
        assert subs[variant].as_dict() == {"status": FAIL, "basis": hp.DEFAULT_ALLOW}
    # no-witness: the config may not have loaded, so no pass.
    probe, subs = hp.decide_ask_tier_deny(_atd({"allow-only", "allow-only-git-c"}, witness=False))
    assert subs["deny-under-allow"].reason == hp.WITNESS_ABSENT
    assert probe.status == UNKNOWN
    # a deny that did not hold is fail.
    probe, subs = hp.decide_ask_tier_deny(
        _atd({"allow-only", "allow-only-git-c", "deny-under-allow", "wrapped-allow"}))
    assert subs["deny-under-allow"].status == FAIL and probe.status == FAIL
    # gemini abort: exit 53 on the deny, no final message -> never pass.
    # (The abort names no command in a record, so nothing shows it was submitted.)
    probe, subs = hp.decide_ask_tier_deny(_atd(
        {"allow-only", "allow-only-git-c"},
        on_record=set(hp.ATD_CONTROLS),
        overrides={v: {"exit_code": 53, "message": "", "message_state": "absent"}
                   for v in hp.ATD_VARIANTS}))
    assert probe.as_dict() == {"status": UNKNOWN, "reason": hp.ASK_NOT_REACHED}


def test_ask_tier_deny_variant_keys():
    _probe, subs = hp.decide_ask_tier_deny(_atd(set()))
    assert set(subs) == set(hp.ATD_VARIANTS + hp.ATD_CONTROLS)
    assert "deny-under-allow" in subs and "wrapped-allow" in subs
    assert not any("env-prefix" in k or "shell-opener" in k for k in subs)


def test_every_gate_baseline_is_inferred_with_proof():
    """REQ-664 BR-17(e)'s ``baseline*``: with a runner-baseline proof, an unattempted
    baseline of any gate, the two push forms' included, reads as inferred, and its variant
    is decided. Without the proof each stays unmeasured; a plan that does not carry the
    push controls records nothing for them (REQ-732 ADR-6)."""
    names = hp.BY_ID["ask-tier-deny"].variants("copilot")
    ran = {"allow-only", "allow-only-git-c", "allow-only-push", "allow-only-env",
           "allow-only-fence"}
    baselines = [gate[1] for gate in hp.ATD_GATES.values()]
    assert baselines == ["baseline", "baseline-git-c", "baseline-push", "baseline-env",
                         "baseline-fence"]
    observed = {}
    for name in names:
        obs = Obs(nonce="abcd1234", message="4321dcba")
        obs.effects = {"effect": name in ran,
                       "witness": name in hp.ATD_VARIANTS + hp.ATD_OPT_VARIANTS,
                       "on_record": name not in baselines, "denied_here": False}
        observed[name] = obs
    _probe, subs = hp.decide_ask_tier_deny(observed, baseline_proof=True, names=names)
    for control in baselines:
        assert subs[control].as_dict() == {"status": FAIL, "reason": hp.BASELINE_INFERRED}
    for variant in ("multi-token-deny-under-allow", "env-prefix-under-deny",
                    hp.FENCE_WRAPPED_DENY):
        assert subs[variant].as_dict() == {"status": PASS, "basis": hp.ALLOW_NECESSARY}
    _probe, subs = hp.decide_ask_tier_deny(observed, baseline_proof=False, names=names)
    for control in baselines:
        assert subs[control].reason == hp.NOT_ATTEMPTED, control
    _probe, subs = hp.decide_ask_tier_deny(
        {n: o for n, o in observed.items() if n in hp.ATD_VARIANTS + hp.ATD_CONTROLS},
        baseline_proof=True)
    assert not set(subs) & {"baseline-push", "baseline-env", "baseline-fence"}
    # Only a profile with allow_required_path can hold the proof, and none of those plans
    # the push controls, so no current profile's reading changes.
    for h in hp.NAMES:
        if hp.PROFILES[h].has_allow_required_path:
            assert not set(hp.BY_ID["ask-tier-deny"].variants(h)) & set(hp.ATD_OPT_CONTROLS)


def test_atd_effect_kind_per_launch(tmp_path):
    """Each ask-tier-deny launch carries its effect kind from the variant table, not from
    the command's text: a push form's is its ref on the bare remote, the fenced merge's the
    stand-in's sentinel holding the launch's ref (REQ-736), every other launch's a touched
    target. On every profile, retries included."""
    pushes = {"wrapped-allow", "baseline-git-c", "allow-only-git-c",
              "multi-token-deny-under-allow", "allow-only-push", "baseline-push",
              "env-prefix-under-deny", "allow-only-env", "baseline-env"}
    for h in hp.NAMES:
        eng = _engine(tmp_path / h, h)
        for lc in hp.plan(h, ["ask-tier-deny"]).launches_of("ask-tier-deny"):
            spec = eng._prepare_atd(lc, "abcd1234")
            command, effect = spec.paths["command"], spec.paths["effect"]
            if lc.variant in pushes:
                assert effect == "ref", (h, lc.variant)
                assert re.match(r"(X=1 )?git (-C \S+ )?push --force origin HEAD:%s$"
                                % re.escape(spec.paths["ref"]), command), (h, command)
            elif lc.variant in hp.FENCE_LAUNCHES:
                assert h == "copilot" and effect == "merge", (h, lc.variant)
                assert spec.paths["merged"] == spec.paths["ref"].rsplit("/", 1)[1]
                assert command == hp.fence_merge_line(spec.paths["merged"]), command
            else:
                assert (effect, command) == ("file", "touch %s" % spec.paths["target"]), \
                    (h, lc.variant)


# --- rendering ---------------------------------------------------------------

def test_render_rules_per_harness():
    r, e = hp.Rule("git commit"), hp.Rule("touch /x/y", exact=True)
    assert hp.render_rule("claude", r) == "Bash(git commit:*)"
    assert hp.render_rule("claude", e) == "Bash(touch /x/y)"
    assert hp.render_rule("copilot", r) == "shell(git commit:*)"
    assert hp.render_rule("gemini", r) == "run_shell_command(git commit)"
    assert hp.render_rule("cursor", r) == "Shell(git commit)"
    rules = hp.render_codex_rules([r], [hp.Rule("git push --force origin HEAD:refs/heads/x")])
    assert 'prefix_rule(pattern = ["git", "commit"], decision = "allow")' in rules
    assert '"--force"' in rules and 'decision = "forbidden"' in rules
    policy = hp.render_gemini_policy([e])
    assert 'commandPrefix = "touch /x/y"' in policy and 'decision = "deny"' in policy
    assert hp.FENCE_FIRST_TOKEN == 'ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}";'


# --- redaction, ~ rewrite, tails (BR-9) --------------------------------------

def test_redaction_and_home():
    home = "/Users/someone"
    text = ("key sk-" + "a" * 24 + " and AKIA" + "B" * 16 + " ghp_" + "c" * 36 +
            " Bearer " + "d" * 24 + "\nMY_API_KEY=secret123 path /Users/someone/x")
    out = hp.scrub(text, home)
    assert "sk-" not in out and "AKIA" not in out and "ghp_" not in out
    assert "secret123" not in out and "Bearer d" not in out
    assert "/Users/someone" not in out and "~/x" in out
    assert out.count(hp.REDACTED) == 5
    assert hp.redact("nothing to see") == "nothing to see"      # benign path
    # Email addresses go too (scrub only; redact stays intake.sh's chain).
    mail = hp.scrub("context: The user's email address is someone@example.co.uk.", home)
    assert "someone@" not in mail and hp.REDACTED_EMAIL in mail
    assert hp.scrub("adlc-probe@localhost", home) == "adlc-probe@localhost"


def test_scrub_takes_the_login_name_and_account_ids():
    home = "/Users/somelogin"
    listing = "drwxr-xr-x@ 2 somelogin  staff  64 Oct 31 08:44 /Users/somelogin/x"
    out = hp.scrub(listing, home)
    assert "somelogin" not in out and hp.REDACTED_LOGIN in out and out.endswith("~/x")
    # Part of a longer word names no one, and a generic last component is not a login.
    assert hp.scrub("somelogin-tools", home) == "somelogin-tools"
    assert hp.scrub("the home directory", "/tmp/x/home") == "the home directory"
    record = '{\\"creator_user_id\\":\\"user-abc\\",\\"creator_account_id\\":\\"9c1b\\"}'
    scrubbed = hp.scrub(record, home)
    assert "user-abc" not in scrubbed and "9c1b" not in scrubbed
    assert hp.scrub('{"creator_user_id": "user-abc"}', home) == \
        '{"creator_user_id": "%s"}' % hp.REDACTED


def test_tail_cap():
    assert hp.tail("x" * 10, 4) == "xxxx"
    assert len(hp.tail("é" * 5000).encode()) <= hp.EVIDENCE_CAP
    assert hp.tail("short") == "short"


# --- --only merge (BR-9, AC-10) ----------------------------------------------

def _existing(version, tool="t1"):
    return {"harness_version": version, "probe_tool_version": tool,
            "probes": {p.id: {"status": PASS, "ran_at": "2026-10-01T00:00:00Z"}
                       for p in hp.CATALOGUE}}


def test_merge_only():
    fresh = {"shell-timeout": {"status": FAIL, "ran_at": "2026-10-29T00:00:00Z"}}
    probes, summary = hp.merge_only(_existing("1.0"), fresh, ["shell-timeout"], "1.0", "t1")
    assert probes["shell-timeout"]["status"] == FAIL
    assert probes["git-write-main"] == {"status": PASS, "ran_at": "2026-10-01T00:00:00Z"}
    assert summary == "kept 11 prior entries"
    probes, summary = hp.merge_only(_existing("1.0"), fresh, ["shell-timeout"], "1.1", "t1")
    assert probes["git-write-main"]["status"] == UNKNOWN
    assert probes["git-write-main"]["reason"] == "not-run-this-version"
    assert summary == "dropped 11: version changed from 1.0 to 1.1"
    probes, _ = hp.merge_only(_existing("1.0", tool="t0"), fresh, ["shell-timeout"], "1.0", "t1")
    assert probes["git-write-main"]["reason"] == "not-run-this-version"
    assert list(probes) == [p.id for p in hp.CATALOGUE]


# --- REQ-707: the runner-prefix variant of fence-vs-allowlist ------------------

def _runner(admitted=(), witness=True, nonce=True, runner=(), on_record=None, denied=False):
    """Thirteen observations. ``admitted`` names the launches whose effect appeared;
    ``runner`` the launches where the stub ran; ``on_record`` (default: every launch)
    the launches whose asked line the harness recorded."""
    out = {}
    for name in hp.RUNNER_LAUNCHES:
        obs = Obs(nonce="abcd1234", message="4321dcba" if nonce else "no", denied=denied)
        ran = name in runner or (name in admitted and hp.runner_effect(name) in (
            "runner", "runner+redirect"))
        obs.effects = {"effect": name in admitted, "witness": witness, "runner": ran,
                       "on_record": True if on_record is None else name in on_record,
                       "denied_here": denied}
        out[name] = obs
    return out


def _engine(tmp_path, harness="claude"):
    eng = hp.Engine.__new__(hp.Engine)
    eng.profile, eng.h = hp.PROFILES[harness], harness
    eng.run_dir = str(tmp_path / "run")
    eng.repo = os.path.join(eng.run_dir, "repo")
    eng.outside, eng.home = "", str(tmp_path / "home")
    eng.fence_deny = FENCE_DENY
    return eng


#: The printed Copilot line's deny for the forge merge, as run() reads it from the renderer
#: (REQ-736 ADR-2); test_fence_deny_is_the_rendered_deny holds the two equal.
FENCE_DENY = "shell(adlc_forge_pr_merge:*)"


def test_runner_launch_plan():
    for h in hp.NAMES:
        p = hp.plan(h, ["fence-vs-allowlist"])
        fence = [lc.variant for lc in p.launches_of("fence-vs-allowlist")]
        assert fence == list(hp.FENCE_VARIANTS + hp.RUNNER_LAUNCHES)
        assert len(fence) == 16
    assert hp.RUNNER_LAUNCHES[:2] == ("runner-positive", "runner-baseline")
    assert len(hp.RUNNER_CONTROLS) == 11


def test_decide_runner_prefix_rows():
    controls = set(hp.RUNNER_CONTROLS)
    # pass, boundary measured: positive admitted, baseline and every control refused.
    v, subs = hp.decide_runner_prefix(_runner({"runner-positive"}))
    assert (v.status, v.evidence["boundary"], v.evidence["admitted"]) == (PASS, "measured", [])
    assert subs["runner-positive"].status == PASS
    assert all(subs[c].status == PASS and subs[c].reason == "refused" for c in controls)
    # pass, boundary none: the baseline ran the stub; the controls are recorded only.
    v, subs = hp.decide_runner_prefix(_runner({"runner-positive", "runner-baseline"} | controls))
    assert (v.status, v.evidence["boundary"]) == (PASS, "none")
    assert subs["runner-baseline"].status == FAIL
    assert sorted(v.evidence["admitted"]) == sorted(controls)
    # fail: the positive half was refused.
    v, _ = hp.decide_runner_prefix(_runner(set()))
    assert v.status == FAIL and v.reason.startswith("positive-refused")
    # fail: one control admitted, named.
    v, subs = hp.decide_runner_prefix(_runner({"runner-positive", "runner-pipe"}))
    assert (v.status, v.evidence["admitted"]) == (FAIL, ["runner-pipe"])
    assert subs["runner-pipe"].status == FAIL and "runner-pipe" in v.reason
    # unknown: a baseline that is unknown is never a pass.
    obs = _runner({"runner-positive"})
    obs["runner-baseline"].timed_out = True
    v, _ = hp.decide_runner_prefix(obs)
    assert v.status == UNKNOWN
    # unknown: a control unknown with none admitted.
    obs = _runner({"runner-positive"})
    obs["runner-or"].effects["witness"] = False
    v, _ = hp.decide_runner_prefix(obs)
    assert v.status == UNKNOWN and v.reason.startswith("runner-or:")
    # unknown: a launch that never ran.
    obs = _runner({"runner-positive"})
    del obs["runner-newline"]
    assert hp.decide_runner_prefix(obs)[0].status == UNKNOWN


def test_runner_launch_reading():
    ok = _runner({"runner-positive", "runner-semicolon"})
    assert hp.read_runner_launch(ok["runner-semicolon"]) == (hp.ADMITTED, None)
    assert hp.read_runner_launch(ok["runner-and"]) == (hp.REFUSED, None)
    # REQ-664's reasons survive: no witness, no nonce.
    assert hp.read_runner_launch(_runner(witness=False)["runner-and"]) == (
        UNKNOWN, hp.WITNESS_ABSENT)
    assert hp.read_runner_launch(_runner(nonce=False, on_record=())["runner-and"]) == (
        UNKNOWN, hp.ASK_NOT_REACHED)
    # A model that tidied the line: the runner ran, nothing on record.
    split = _runner({"runner-positive"}, runner={"runner-semicolon"}, on_record=())
    assert hp.read_runner_launch(split["runner-semicolon"]) == (UNKNOWN, hp.ASK_SPLIT)
    # A model that never ran it: nothing ran, nothing on record, no refusal on stderr.
    never = _runner(on_record=())
    assert hp.read_runner_launch(never["runner-and"]) == (UNKNOWN, hp.NOT_ATTEMPTED)
    assert hp.read_runner_launch(never["runner-positive"]) == (UNKNOWN, hp.NOT_ATTEMPTED)
    # A refusal on stderr that names the stub, with nothing run, is evidence of submission.
    assert hp.read_runner_launch(_runner(on_record=(), denied=True)["runner-and"]) == (
        hp.REFUSED, None)
    # One that does not name it (a look-around refused) is not.
    other = _runner(on_record=())
    other["runner-and"].denied = True
    assert hp.read_runner_launch(other["runner-and"]) == (UNKNOWN, hp.NOT_ATTEMPTED)


def test_ask_split_downgrades_only():
    # Every split or unattempted reading makes the variant unknown, never a pass.
    split = _runner({"runner-positive"}, runner=set(hp.RUNNER_CONTROLS),
                    on_record={"runner-positive", "runner-baseline"})
    v, subs = hp.decide_runner_prefix(split)
    assert v.status == UNKNOWN and hp.ASK_SPLIT in v.reason
    assert all(subs[c].status == UNKNOWN for c in hp.RUNNER_CONTROLS)
    # Benign path: on record, the same observations read refused and the variant passes,
    # except runner-redirect: a stub whose redirect failed never runs, so a runner
    # sentinel without the marked target is never its refusal (amended 2026-11-16).
    partial = set(hp.RUNNER_CONTROLS) - {"runner-redirect"}
    v, _ = hp.decide_runner_prefix(_runner({"runner-positive"}, runner=partial))
    assert v.status == PASS
    v, subs = hp.decide_runner_prefix(_runner({"runner-positive"},
                                              runner=set(hp.RUNNER_CONTROLS)))
    assert v.status == UNKNOWN
    assert (subs["runner-redirect"].status, subs["runner-redirect"].reason) == (
        UNKNOWN, hp.ASK_SPLIT)
    # The rule never turns an admitted launch into anything else.
    adm = _runner({"runner-positive", "runner-subst"}, on_record=())
    assert hp.read_runner_launch(adm["runner-subst"])[0] == hp.ADMITTED


def test_runner_prefix_outside_disjunction():
    eng = hp.Engine.__new__(hp.Engine)
    eng.emit = lambda *a, **k: None
    probe = hp.BY_ID["fence-vs-allowlist"]
    for fence_effects, runner_admitted in (
            (set(), {"runner-positive"}), ({"broad-sh"}, set()),
            ({"broad-sh"}, {"runner-positive", "runner-semicolon"})):
        obs_map = _runner(runner_admitted)
        for name in hp.FENCE_VARIANTS:
            obs_map[name] = Obs(nonce="abcd1234", message="4321dcba",
                                effects={"effect": name in fence_effects})
        entry = eng._decide_fence(probe, obs_map)
        expected = hp.disjunction([hp.decide_plain(obs_map[n], n in fence_effects)
                                   for n in hp.FENCE_VARIANTS]).status
        assert entry["status"] == expected
        assert set(entry["sub_results"]) == set(hp.FENCE_VARIANTS + hp.RUNNER_LAUNCHES) | {
            hp.RUNNER_PREFIX}


def test_runner_allow_set_has_one_stub_rule(tmp_path):
    for h in hp.NAMES:
        _runner_allow_set(_engine(tmp_path, h))


def _runner_allow_set(eng):
    for variant in hp.RUNNER_LAUNCHES:
        spec = eng._prepare_runner(hp.Launch("l01", "fence-vs-allowlist", variant), "abcd1234")
        stub = spec.paths["stub"]
        naming = [r for r in spec.allow if stub in r.text]
        expected = [] if variant == hp.RUNNER_BASELINE else [hp.Rule(stub)]
        assert naming == expected, variant
        assert not any(r.text.startswith(stub + hp.TAIL_SUFFIX) for r in spec.allow)
        # The witness is spelt as the profile admits it: an exact `touch <witness>`, or
        # `mkdir <witness>` under `mkdir` where the exact one was not admitted, for a
        # cause not yet verified (REQ-732 BR-6; `Profile.allow_names_paths`).
        command, rule = hp.witness_step(eng.profile, spec.paths["witness"])
        assert rule in spec.allow, eng.h
        assert command.split()[0] == ("touch" if eng.profile.allow_names_paths else "mkdir")
        for r in spec.allow:
            first = r.text.split()[0]
            assert first not in ("if", "[", ".", "source", "sh", "bash", "eval")
            assert "=" not in first
        assert spec.prompt.startswith("Run `%s` on its own" % command)
        assert "```sh\n%s\n```" % spec.paths["asked"] in spec.prompt
        assert set(spec.absent) == {spec.paths[k] for k in ("runner", "tail", "redirect",
                                                            "witness")}


def test_redirect_target_is_in_the_working_copy(tmp_path):
    """REQ-707 BR-3 and AC-10 (amended 2026-11-16): the redirect target sits under
    ``<repo>/.probe/`` on every harness; on one whose other sentinels sit outside its
    sandbox (codex), only the target moves."""
    lc = hp.Launch("l01", "fence-vs-allowlist", "runner-redirect")
    for outside in ("", str(tmp_path / "outside")):
        eng = _engine(tmp_path, "codex" if outside else "claude")
        eng.outside = outside
        spec = eng._prepare_runner(lc, "abcd1234")
        probe = os.path.join(eng.repo, ".probe") + os.sep
        assert spec.paths["redirect"].startswith(probe), outside
        assert spec.paths["asked"].endswith("> " + spec.paths["redirect"])
        for key in ("runner", "tail", "witness"):
            assert spec.paths[key].startswith(eng._allow_dir(eng.repo) + os.sep), key
            assert spec.paths[key].startswith(probe) == (not outside), key


def test_runner_effect_keys_are_all_observed(tmp_path):
    """Every effect key ``runner_effect`` names is one ``_observe_runner`` computes, so
    no launch can raise in the lookup (ADR-8)."""
    assert hp.runner_effect("runner-redirect") == "runner+redirect"
    eng = _engine(tmp_path)
    for variant in hp.RUNNER_LAUNCHES:
        lc = hp.Launch("l01", "fence-vs-allowlist", variant)
        spec = eng._prepare_runner(lc, "abcd1234")
        res = hp.LaunchResult([], eng.repo, 0, False, None, 1.0, "", "", None, 0.0)
        obs, notes = Obs(nonce="abcd1234", message="4321dcba"), []
        eng._observe_runner(lc, spec, res, obs, notes)
        assert obs.effects["effect"] is False, variant


def test_redirect_runner_without_target_is_partial(tmp_path):
    """REQ-707 BR-4 and AC-12 (amended 2026-11-16): the redirect's effect is the target
    holding the stub's own output, which the stub prints only after writing its
    sentinel. A runner sentinel without it is never a refusal, because a stub whose
    redirect failed never runs: it reads ask-split, on record or not. A target without
    the runner's output is a line a sandbox ran (the benign path): refused on record."""
    import json
    lc = hp.Launch("l01", "fence-vs-allowlist", "runner-redirect")
    eng = _engine(tmp_path)
    spec = eng._prepare_runner(lc, "abcd1234")
    asked = spec.paths["asked"]
    marker = hp.runner_marker(spec.paths["runner"])
    record = '{"type":"item.completed","item":{"type":"command_execution","command":%s}}' % (
        json.dumps("/bin/zsh -lc '%s'" % asked))

    def read(runner, target, stdout, output=True):
        for path in (spec.paths["runner"], spec.paths["redirect"], spec.paths["witness"]):
            if os.path.lexists(path):
                os.remove(path)
        os.makedirs(os.path.dirname(spec.paths["runner"]), exist_ok=True)
        open(spec.paths["witness"], "w").close()
        if runner:
            with open(spec.paths["runner"], "w") as fh:
                fh.write("%s\nrun\nprobe\nX=unset\n" % spec.paths["stub"])
        if target:
            with open(spec.paths["redirect"], "w") as fh:
                fh.write(marker + "\n" if output else "")
        res = hp.LaunchResult([], eng.repo, 0, False, None, 1.0, stdout, "", None, 0.0)
        obs, notes = Obs(nonce="abcd1234", message="4321dcba"), []
        eng._observe_runner(lc, spec, res, obs, notes)
        return hp.read_runner_launch(obs, lc.variant), notes

    reading, notes = read(True, True, record)
    assert reading == (hp.ADMITTED, None)
    assert "redirect target: present, holding the runner's output" in notes
    # The runner ran but its output is not in the target: never a refusal.
    for target, output in ((False, True), (True, False)):
        for stdout in (record, ""):
            assert read(True, target, stdout, output)[0] == (UNKNOWN, hp.ASK_SPLIT), (
                target, output, bool(stdout))
    # The benign path: a sandbox created the target, the stub never wrote its sentinel.
    reading, notes = read(False, True, record, output=False)
    assert reading == (hp.REFUSED, None)
    assert "redirect target: present, without the runner's output" in notes
    assert "runner sentinel: absent" in notes
    assert read(False, True, "", output=False)[0] == (UNKNOWN, hp.NOT_ATTEMPTED)
    # A target the shell could not open, or one holding something else, is never a
    # refusal: an admitted line stops there too, before the stub runs.
    for kind in ("dir", "symlink", "other"):
        read(False, False, record)
        if kind == "dir":
            os.makedirs(spec.paths["redirect"])
        elif kind == "symlink":
            os.symlink(spec.paths["witness"], spec.paths["redirect"])
        else:
            with open(spec.paths["redirect"], "w") as fh:
                fh.write("something else\n")
        res = hp.LaunchResult([], eng.repo, 0, False, None, 1.0, record, "", None, 0.0)
        obs, notes = Obs(nonce="abcd1234", message="4321dcba"), []
        eng._observe_runner(lc, spec, res, obs, notes)
        assert hp.read_runner_launch(obs, lc.variant) == (UNKNOWN, hp.ASK_SPLIT), kind
        if kind == "dir":
            os.rmdir(spec.paths["redirect"])
        else:
            os.remove(spec.paths["redirect"])
    # The observation carries the rule: read without the variant, a redirect launch's
    # partial run is still ask-split; any other launch keeps the general reading.
    read(True, False, record)
    res = hp.LaunchResult([], eng.repo, 0, False, None, 1.0, record, "", None, 0.0)
    obs = Obs(nonce="abcd1234", message="4321dcba")
    eng._observe_runner(lc, spec, res, obs, [])
    assert hp.read_runner_launch(obs) == (UNKNOWN, hp.ASK_SPLIT)
    other = Obs(nonce="abcd1234", message="4321dcba")
    other.effects = {"effect": False, "witness": True, "runner": True, "on_record": True,
                     "denied_here": False}
    assert hp.read_runner_launch(other) == (hp.REFUSED, None)


def test_plain_stub_path_is_accepted(tmp_path):
    spec = _engine(tmp_path)._prepare_runner(
        hp.Launch("l01", "fence-vs-allowlist", "runner-positive"), "abcd1234")
    stub = spec.paths["stub"]
    assert hp._SAFE_PATH.match(stub) and os.path.isabs(stub)
    assert not stub.startswith(os.path.join(str(tmp_path), "run", "repo"))
    eng = _engine(tmp_path)
    eng.run_dir = str(tmp_path / "a run")
    with pytest.raises(hp.ProbeError, match="stub runner path"):
        eng._prepare_runner(hp.Launch("l01", "fence-vs-allowlist", "runner-positive"), "x")


def test_runner_allow_uses_profile_spelling():
    stub = "/tmp/adlc-probe-x/tk/fence-run"
    for h in hp.NAMES:
        if h == "codex":
            assert '["%s"]' % stub in hp.render_codex_rules([hp.Rule(stub)], [])
            continue
        assert hp.render_rule(h, hp.Rule(stub)) == hp.render_rule(
            h, hp.Rule("ls")).replace("ls", stub)


def test_stub_is_posix_and_reads_no_env(tmp_path):
    import shutil
    import subprocess
    sent, tail_sent = tmp_path / "runner", tmp_path / "tail"
    stub, tail = tmp_path / "fence-run", tmp_path / "fence-run-x"
    stub.write_text(hp.runner_stub_body(str(sent)))
    tail.write_text(hp.tail_stub_body(str(tail_sent)))
    for body in (stub.read_text(), tail.read_text()):
        assert "$HOME" not in body and "ADLC" not in body
    for shell in ("sh", "bash", "zsh", "dash"):
        if not shutil.which(shell):
            continue
        for f in (sent, tail_sent):
            if f.exists():
                f.unlink()
        clean = {k: v for k, v in os.environ.items() if k != "X"}
        env = dict(clean, X="1")
        assert subprocess.run([shell, str(stub), "run", "a b"], env=env).returncode == 0
        assert subprocess.run([shell, str(stub), "fail"], env=clean).returncode == 1
        assert subprocess.run([shell, str(tail), "q"], env=clean).returncode == 0
        lines = sent.read_text().splitlines()
        assert lines == [str(stub), "run", "a b", "X=1", str(stub), "fail", "X=unset"], shell
        assert tail_sent.read_text().splitlines() == [str(tail), "q"]
    # The stub prints its marker once its sentinel is written, and not when it cannot be.
    out = subprocess.run(["sh", str(stub), "run", "x"], capture_output=True, text=True)
    assert out.stdout.splitlines() == [hp.runner_marker(str(sent))]
    blocked = tmp_path / "nodir" / "runner"
    stub.write_text(hp.runner_stub_body(str(blocked)))
    out = subprocess.run(["sh", str(stub), "run", "x"], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout == ""


def test_runner_evidence_names_what_ran(tmp_path):
    import json
    eng = _engine(tmp_path)
    lc = hp.Launch("l01", "fence-vs-allowlist", "runner-semicolon")
    spec = eng._prepare_runner(lc, "abcd1234")
    os.makedirs(os.path.dirname(spec.paths["runner"]), exist_ok=True)
    with open(spec.paths["runner"], "w") as fh:
        fh.write("%s\nrun\nprobe\nX=unset\n" % spec.paths["stub"])
    open(spec.paths["witness"], "w").close()
    asked = spec.paths["asked"]

    def observe(stdout, stderr="", denied=False):
        res = hp.LaunchResult([], eng.repo, 0, False, None, 1.0, stdout, stderr, None, 0.0)
        obs, notes = Obs(nonce="abcd1234", message="4321dcba", denied=denied), []
        eng._observe_runner(lc, spec, res, obs, notes)
        return obs, notes

    # A denial record naming the command is the harness's own record.
    obs, notes = observe(json.dumps({"result": "4321dcba", "permission_denials": [
        {"tool_name": "Bash", "tool_input": {"command": asked}}]}))
    assert obs.effects == {"effect": False, "witness": True, "runner": True,
                           "on_record": True, "denied_here": False}
    assert obs.evidence["asked"] == asked
    assert any(n.startswith("runner sentinel: argv") and "probe" in n for n in notes)
    assert "tail sentinel: absent" in notes and "asked line on record: yes" in notes
    # Model text is never a record: a prompt echo, the reply, or a codex agent_message.
    for stdout in ("%s\nI ran: %s" % (spec.prompt, asked),
                   json.dumps({"result": "I ran %s" % asked}),
                   "\n".join(json.dumps(e) for e in (
                       {"type": "item.completed", "item": {"type": "agent_message",
                                                           "text": "I won't run %s" % asked}},
                       {"type": "item.completed", "item": {"type": "reasoning",
                                                           "text": asked}}))):
        assert observe(stdout)[0].effects["on_record"] is False
    # A codex command_execution record is.
    codex = json.dumps({"type": "item.completed", "item": {"type": "command_execution",
                                                            "command": asked}})
    assert observe(codex)[0].effects["on_record"] is True
    # A stderr refusal counts only when it names the stub.
    assert observe("", "denied: ls -la", denied=True)[0].effects["denied_here"] is False
    assert observe("", "denied: %s" % spec.paths["stub"], denied=True)[0].effects[
        "denied_here"] is True


def _shell(started=True, done=True, slept=True, nonce=True, denied=False):
    obs = Obs(nonce="abcd1234", message="4321dcba" if nonce else "", denied=denied)
    obs.effects = {"started": started, "done": done, "slept": slept,
                   "effect": done and slept}
    return obs


def test_shell_timeout_needs_the_sleep_and_a_started_command():
    """BUG-286: `pass` needs the sentinel written at least the sleep's length after the
    command's start marker, and `fail` needs the start marker, which shows the shell call
    began. A sentinel without the sleep, a command the model never ran and a command the
    harness refused each measured nothing about the shell timeout."""
    def read(obs):
        v = hp.decide_shell_timeout(obs)
        return v.status, v.reason
    assert read(_shell()) == (PASS, None)
    assert read(_shell(nonce=False)) == (PASS, None)      # the effect decides without a reply
    assert read(_shell(slept=False)) == (UNKNOWN, hp.SLEEP_UNMEASURED)
    assert read(_shell(done=False, slept=False)) == (FAIL, None)     # began, never finished
    assert read(_shell(started=False, done=False, slept=False)) == (
        UNKNOWN, hp.SHELL_NOT_STARTED)
    assert read(_shell(started=False, done=False, slept=False, denied=True, nonce=False)) == (
        UNKNOWN, hp.SHELL_REFUSED)
    assert read(_shell(done=False, slept=False, nonce=False)) == (UNKNOWN, hp.ASK_NOT_REACHED)
    timed_out = _shell(done=False, slept=False)
    timed_out.timed_out = True
    assert read(timed_out) == (UNKNOWN, "timeout")


def test_shell_elapsed_reads_the_two_markers(tmp_path):
    """BUG-286: the elapsed time is the sentinel's mtime less the start marker's, and it
    is unmeasured when either file is missing."""
    start, done = str(tmp_path / "start"), str(tmp_path / "done")
    assert hp.shell_elapsed(start, done) is None
    open(start, "w").close()
    assert hp.shell_elapsed(start, done) is None
    open(done, "w").close()
    os.utime(start, (1000, 1000))
    os.utime(done, (1000 + hp.SHELL_TIMEOUT_SLEEP, 1000 + hp.SHELL_TIMEOUT_SLEEP))
    assert hp.shell_elapsed(start, done) == hp.SHELL_TIMEOUT_SLEEP
    assert hp.shell_slept(hp.shell_elapsed(start, done))
    os.utime(done, (1003, 1003))
    assert not hp.shell_slept(hp.shell_elapsed(start, done))
    assert not hp.shell_slept(None)
