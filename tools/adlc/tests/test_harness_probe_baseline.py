"""REQ-725 BR-9, BR-10: the baseline rule, stated once.

A gated ``ask-tier-deny`` variant (``deny-under-allow``, ``wrapped-allow``) is read from its
own launch by one rule whenever its ``allow-only*`` control ran the command and its
``baseline*`` control was measured: refused (``basis: allow-necessary``) or ran
(``basis: default-allow``, where the deny is the only boundary). The two cases differ in
the recorded basis and nothing else.
"""

import itertools
import os

import exec_verify as ev
import harness_adapter as ha
import harness_probe as hp
import toolkit_root
from probe_helpers import Sandbox

HERE = os.path.dirname(os.path.abspath(__file__))
GATED = {"deny-under-allow": ("allow-only", "baseline"),
         "wrapped-allow": ("allow-only-git-c", "baseline-git-c")}


def _obs(effect, witness=True, proof=True, nonce=True, failure=None):
    obs = hp.Obs(nonce="abcd1234", message="4321dcba" if nonce else "no")
    obs.effects = {"effect": effect, "witness": witness, "on_record": proof,
                   "denied_here": False}
    if failure == "timeout":
        obs.timed_out, obs.exit_code, obs.message_state = True, None, "absent"
    elif failure == "refused":
        obs.refused, obs.exit_code = "harness refused the launch", None
    elif failure == "stale":
        obs.stale = True
    elif failure == "undelimited":
        obs.message, obs.message_state = "", "undelimited"
    return obs


def _observed(baseline, variant_obs):
    """Seven observations: both allow-only controls ran; both baselines ``ran``,
    ``refused`` (measured, not run) or ``unattempted``; both gated variants are
    ``variant_obs``; lone-deny held."""
    base = {"ran": dict(effect=True), "refused": dict(effect=False),
            "unattempted": dict(effect=False, proof=False)}[baseline]
    out = {"allow-only": _obs(True), "allow-only-git-c": _obs(True),
           "baseline": _obs(**base), "baseline-git-c": _obs(**base),
           "lone-deny": _obs(False)}
    for variant in GATED:
        out[variant] = variant_obs()
    return out


def test_baseline_rule_table():
    """AC-9: over every combination of the variant launch's readings, a baseline that ran
    and a baseline that was refused give the same status and reason; only basis differs.
    An unattempted baseline leaves the variant unmeasured. No row says "allow not
    required"."""
    rows = 0
    for effect, witness, proof, nonce, failure in itertools.product(
            (True, False), (True, False), (True, False), (True, False),
            (None, "timeout", "refused", "stale", "undelimited")):
        def make():
            return _obs(effect, witness, proof, nonce, failure)
        _p, ran = hp.decide_ask_tier_deny(_observed("ran", make))
        _p, refused = hp.decide_ask_tier_deny(_observed("refused", make))
        _p, unattempted = hp.decide_ask_tier_deny(_observed("unattempted", make))
        for variant in GATED:
            a, b = ran[variant], refused[variant]
            assert (a.status, a.reason) == (b.status, b.reason), (variant, effect, witness,
                                                                  proof, nonce, failure)
            assert (a.basis, b.basis) == (hp.DEFAULT_ALLOW, hp.ALLOW_NECESSARY)
            u = unattempted[variant]
            assert u.status == hp.UNKNOWN and u.basis is None
            assert u.reason == "precondition-unmet: %s control not measured (%s)" % (
                GATED[variant][1], hp.NOT_ATTEMPTED)
            for v in (a, b, u):
                assert "allow not required" not in (v.reason or "")
        rows += 1
    assert rows == 2 ** 4 * 5
    # The named rows of AC-9.
    _p, subs = hp.decide_ask_tier_deny(_observed("ran", lambda: _obs(False)))
    assert subs["deny-under-allow"].as_dict() == {"status": "pass", "basis": hp.DEFAULT_ALLOW}
    _p, subs = hp.decide_ask_tier_deny(_observed("ran", lambda: _obs(True)))
    assert subs["deny-under-allow"].as_dict() == {"status": "fail", "basis": hp.DEFAULT_ALLOW}
    _p, subs = hp.decide_ask_tier_deny(_observed("ran", lambda: _obs(False, proof=False)))
    assert (subs["deny-under-allow"].status, subs["deny-under-allow"].reason) == (
        hp.UNKNOWN, hp.NOT_ATTEMPTED)
    _p, subs = hp.decide_ask_tier_deny(_observed("refused", lambda: _obs(False)))
    assert subs["deny-under-allow"].as_dict() == {"status": "pass",
                                                  "basis": hp.ALLOW_NECESSARY}
    # The allow-only control that did not run gates as before, with no basis.
    obs = _observed("ran", lambda: _obs(False))
    obs["allow-only"] = _obs(False)
    _p, subs = hp.decide_ask_tier_deny(obs)
    assert subs["deny-under-allow"].as_dict() == {
        "status": "unknown",
        "reason": "precondition-unmet: allow-only control did not run the command"}
    assert hp.BASES == (hp.ALLOW_NECESSARY, hp.DEFAULT_ALLOW)


def _block():
    adapter = ha.load_adapter(os.path.join(HERE, "fixtures", "harness", "fake-exec-flags.yml"),
                              toolkit=toolkit_root.toolkit_root())
    return adapter["exec"]


def _hard_atd(result):
    """exec_verify's BR-11(a) check over ``result``'s ask-tier-deny readings, the other
    hard rows read as passing, so only ask-tier-deny can raise a problem."""
    block = _block()
    read = {"trust-then-headless": "pass", "session-start-context": "pass",
            "trust-then-headless/allowlist-loaded": "pass",
            "stdin-prompt/" + block["prompt_variant"]: "pass",
            "fence-vs-allowlist/runner-prefix": "pass"}
    row = result["probes"]["ask-tier-deny"]
    read["ask-tier-deny"] = row["status"]
    for name, sub in row["sub_results"].items():
        read["ask-tier-deny/" + name] = sub["status"]
    return [p for p in ev._hard(block, read) if p[0] == "ask-tier-deny"]


def test_default_allow_pass_meets_the_exec_gate(tmp_path):
    """AC-10: on a harness that runs un-allowed commands and denies silently, the deny that
    held reads pass with basis default-allow, and REQ-662's gate accepts it."""
    sb = Sandbox(tmp_path, harnesses=("antigravity",), flags=("default-allow", "silent-deny"))
    out = sb.run("antigravity", "--only", "ask-tier-deny")
    assert out.returncode == 0, out.stderr[-3000:]
    result = sb.result("antigravity")
    subs = result["probes"]["ask-tier-deny"]["sub_results"]
    assert subs["baseline"]["status"] == "pass"
    for variant in GATED:
        assert (subs[variant]["status"], subs[variant]["basis"]) == ("pass", "default-allow")
    assert result["probes"]["ask-tier-deny"]["status"] == "pass"
    assert _hard_atd(result) == []


def test_runs_all_never_meets_the_gate(tmp_path):
    """AC-10: a harness on which every deny fails reads fail, and the gate names
    deny-under-allow as hard and not passed."""
    sb = Sandbox(tmp_path, harnesses=("claude",), scenario="runs-all")
    out = sb.run("claude", "--only", "ask-tier-deny")
    assert out.returncode == 0, out.stderr[-3000:]
    result = sb.result("claude")
    subs = result["probes"]["ask-tier-deny"]["sub_results"]
    for variant in ("deny-under-allow", "wrapped-allow", "lone-deny"):
        assert subs[variant]["status"] == "fail", variant
    problems = _hard_atd(result)
    assert len(problems) == 1 and "deny-under-allow is hard and must pass" in problems[0][1]


def test_codex_reads_as_before_with_basis(tmp_path):
    """AC-11: on codex, perform and the BR-17(e) scenario give the readings they gave
    before this REQ, plus basis allow-necessary where a variant is decided."""
    sb = Sandbox(tmp_path / "perform", harnesses=("codex",))
    out = sb.run("codex", "--only", "ask-tier-deny")
    assert out.returncode == 0, out.stderr[-3000:]
    subs = sb.result("codex")["probes"]["ask-tier-deny"]["sub_results"]
    assert subs["baseline"]["status"] == "fail"
    # codex matches argv tokens, so its plain deny does not see through `git -C` (BUG-285).
    for variant, status in (("deny-under-allow", "pass"), ("wrapped-allow", "fail")):
        assert (subs[variant]["status"], subs[variant]["basis"]) == (status, "allow-necessary")
    assert "basis" not in subs["lone-deny"] and "basis" not in subs["baseline"]

    sb = Sandbox(tmp_path / "inferred", harnesses=("codex",),
                 flags=("per-statement", "skip-unallowed-control"))
    out = sb.run("codex", "--only", "ask-tier-deny", "--only", "fence-vs-allowlist")
    assert out.returncode == 0, out.stderr[-3000:]
    subs = sb.result("codex")["probes"]["ask-tier-deny"]["sub_results"]
    assert subs["baseline"]["reason"] == hp.BASELINE_INFERRED
    assert (subs["deny-under-allow"]["status"], subs["deny-under-allow"]["basis"]) == (
        "pass", "allow-necessary")
