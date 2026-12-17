"""REQ-662 stage 3 (TASK-353): the Antigravity CLI's exec block as shipped.

Every value is read through the engine (``exec_adapter.load``) from ``harness/antigravity.yml``
and checked against the committed result file ``.adlc/research/harness-probes/antigravity.json``
(`agy` 1.5.27, 2026-12-09). No case runs a real ``agy``: the binary is passed by name, is a
version stub written here, or is the exec fake in its Antigravity profile
(``fake_harness/exec_harness.py``, installed as ``agy``). The recorded real run is TASK-354's:
the last cases hold its live script to the engine by ``ast`` and by importing its readers
(never running it), and read its captures through the shipped block, the denial reader and
REQ-738's version check.
"""

import ast
import copy
import hashlib
import importlib
import importlib.util
import io
import json
import os
import re
import stat
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import denial_record as dr  # noqa: E402
import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import exec_verify as ev  # noqa: E402
import fence_census as fc  # noqa: E402
import harness_adapter as ha  # noqa: E402
import harness_probe as hp  # noqa: E402
import harness_render as hr  # noqa: E402
import session_record as srec  # noqa: E402
import sprint_exec as se  # noqa: E402

TOOLKIT = eh.TOOLKIT
AGY_YML = os.path.join(TOOLKIT, "harness", "antigravity.yml")
RESULT = os.path.join(TOOLKIT, ".adlc", "research", "harness-probes", "antigravity.json")
ADLC_PY = os.path.join(TOOLKIT, "tools", "adlc", "adlc.py")
#: What `agy --version` printed, under the pin, where the result file was recorded.
AGY_VERSION = "1.5.27"
#: The probe run every exec.probes row cites.
RAN_AT = "2026-12-09T13:15:41Z"
#: The variable that pins `agy`'s version (ADR-23): only `true` turns the updater off.
PIN = "AGY_CLI_DISABLE_AUTO_UPDATE"
BRANCH = "feat/REQ-901-sample"
RUN_DIR = "/run/0123abcd"
SETTINGS = RUN_DIR + "/settings.json"
VALUES = {"worktree": "/abs/repo/.worktrees/REQ-901",
          "last_message": RUN_DIR + "/stdout.last-message.txt", "branch": BRANCH}
#: ADR-23's launch and resume, and the isolation tokens that name the settings document.
LAUNCH = ["--output-format", "json"]
RESUME = ["--output-format", "json", "--conversation"]
ISOLATION = ["--settings", SETTINGS]
#: ADR-23's list, read from `agy --help` at 1.5.27 on 2026-12-09: each flag that approves without
#: asking, picks another agent, directory, project, remote or conversation, takes the prompt or
#: its input another way, or moves the log.
INSTALLED_BYPASSES = (
    "--mode", "--agent", "--add-dir", "--project", "--new-project", "--remote-agent",
    "--remote-control", "--continue", "-c", "-r", "-i", "--prompt-interactive", "--print",
    "--input-format", "--json-schema", "--log-file")
#: The paths under `$HOME/.gemini` that `agy` writes per run, its session and state paths
#: (architecture ADR-27, as ADR-32 amends it from the recorded runs; the manual's `gemini-home`
#: row and the live script's `SESSION_DIRS` name the same tuple). Only the fake writes there.
#: Nothing else under `antigravity-cli/` is excused, `settings.json` included: the engine
#: refuses to launch while it exists (`bypass_config_files`).
GEMINI_SESSION_DIRS = ("antigravity-cli/brain/", "antigravity-cli/log/",
                       "antigravity-cli/cache/", "antigravity-cli/conversations/",
                       "antigravity-cli/conversation_summaries.db",
                       "antigravity-cli/jetbox_summaries_proto.pb", "antigravity-cli/cli.log",
                       "antigravity-cli/implicit/", "antigravity-cli/presence/")
#: The user settings file `agy` documents, whose presence alone refuses a run (ADR-32).
USER_SETTINGS = "$HOME/.gemini/antigravity-cli/settings.json"


def agy():
    """The Antigravity adapter as the exec engine reads it."""
    return ea.load("antigravity", TOOLKIT)


def result():
    return hr.load_result_file(RESULT)


def reading(changes):
    """The committed antigravity.json with ``{probe: status}`` or ``{probe/variant: status}``
    changed, in memory."""
    doc = copy.deepcopy(result())
    for key, status in changes.items():
        probe, _, sub = key.partition("/")
        if sub:
            doc["probes"][probe]["sub_results"][sub]["status"] = status
        else:
            doc["probes"][probe]["status"] = status
    return doc


def with_exec(adapter, **keys):
    """``adapter`` reading an exec block with these keys replaced."""
    return ea.ExecAdapter(dict(adapter.adapter, exec=dict(adapter.block, **keys)), TOOLKIT)


def variant(tmp_path, edits):
    """A copy of harness/antigravity.yml with ``edits`` applied, same basename."""
    text = open(AGY_YML, encoding="utf-8").read()
    for old, new in edits:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    folder = tmp_path / ("v%d" % len(list(tmp_path.glob("v*"))))
    folder.mkdir()
    path = folder / "antigravity.yml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def edit_box_adapter(box, edits):
    """Apply ``edits`` to the sandbox ToolkitRoot's harness/antigravity.yml, the file the
    engine launches from."""
    path = os.path.join(box.toolkit, "harness", "antigravity.yml")
    text = open(path, encoding="utf-8").read()
    for old, new in edits:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def version_stub(directory, pinned, unpinned="1.5.30"):
    """An ``agy`` that answers ``--version`` with ``pinned`` only when the launch's pin
    (``AGY_CLI_DISABLE_AUTO_UPDATE=true``) is in its environment, and ``unpinned`` otherwise,
    as a self-updating binary would. It runs nothing else."""
    directory.mkdir(parents=True, exist_ok=True)
    stub = directory / "agy"
    stub.write_text('#!/bin/sh\nif [ "$#" -eq 1 ] && [ "$1" = "--version" ] && '
                    '[ "$%s" = "true" ]; then\n  echo "%s"\n  exit 0\nfi\necho "%s"\n'
                    % (PIN, pinned, unpinned))
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    return str(stub)


def child_env(box):
    """The environment the fake was started with, as its wrapper dumped it."""
    lines = open(str(box.home / "env-raw-REQ-901.txt")).read().splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def gemini_files(home):
    """Every file under ``home/.gemini``, relative path to bytes."""
    top = os.path.join(str(home), ".gemini")
    out = {}
    for folder, _dirs, files in os.walk(top):
        for name in files:
            full = os.path.join(folder, name)
            with open(full, "rb") as fh:
                out[os.path.relpath(full, top).replace(os.sep, "/")] = fh.read()
    return out


# ---- the verdict (BR-1, BR-11, AC-1, AC-11, AC-17) ------------------------------------------
def test_antigravity_block_loads_and_reads_verified(tmp_path):
    """BR-1, AC-1, AC-11, BR-11: the block loads at exec schema 2 and the verdict over the
    committed antigravity.json reads verified with 1.5.27 installed, on ADR-26's two readings:
    an allowlist-loaded that reads n/a on a settings render with no trust record, and a
    runner-prefix that passes with every control admitted and the probe recording boundary
    none. exec.probes cites every required probe as the 2026-12-09 run recorded it. Through
    `exec_verify.recompute`, the version is read the way the launch runs, under the pin: a stub
    that answers 1.5.27 only with `AGY_CLI_DISABLE_AUTO_UPDATE=true` reads verified. A stale
    cache, `fence_runner_env: refused` and no result file each read unverified."""
    adapter = agy()
    block = adapter.block
    assert block["exec_schema_version"] == ha.EXEC_SCHEMA_VERSION == 2
    assert block["verification"] == "probes" and block["status"] == "verified"
    assert block["harness_version"] == result()["harness_version"] == AGY_VERSION
    assert block["context_delivery"] == "prompt" and block["fence_runner_env"] == "admitted"
    assert (block["allow_render"], block["trust_grant"]) == ("settings", "none")
    verdict = ev.verdict(adapter, result(), AGY_VERSION)
    assert verdict.verified, verdict.summary()
    assert verdict.doctor_line() == "exec: verified"
    assert verdict.readings["trust-then-headless/allowlist-loaded"] == "n/a"
    assert verdict.readings["trust-then-headless/hooks-loaded"] == "pass"
    assert verdict.readings["fence-vs-allowlist/runner-prefix"] == "pass"
    assert verdict.readings[ev.RUNNER_BOUNDARY] == ev.BOUNDLESS == "none"
    assert verdict.readings["ask-tier-deny/baseline"] == "pass"
    assert verdict.readings["ask-tier-deny/wrapped-allow"] == "fail"
    cited = {row["id"]: row for row in block["probes"]}
    assert set(cited) == set(ev.required(block)) and len(cited) == 7
    for probe, row in cited.items():
        record = result()["probes"][probe]
        assert (row["status"], row["ran_at"], row["harness_version"]) == (
            record["status"], record["ran_at"], result()["harness_version"]), probe
        assert row["ran_at"] == RAN_AT, probe
    # The real recompute, through the adapter's version_lookup and the committed result file.
    stub = version_stub(tmp_path / "bin", AGY_VERSION)
    assert ha.version_lookup(adapter.adapter) == {"argv": ["--version"], "env": {PIN: "true"}}
    computed = ev.recompute(adapter, TOOLKIT, stub, {"PATH": "/usr/bin:/bin"})
    assert computed.verified, computed.summary()
    assert ev.installed_version(stub, {"PATH": "/usr/bin:/bin"}) == "1.5.30", \
        "the stub answers the declared version only under the pin"
    # Must-fire cases: each reading's witness flipped, in memory.
    bounded = copy.deepcopy(result())
    bounded["probes"]["fence-vs-allowlist"]["sub_results"]["runner-prefix"]["evidence"][
        "boundary"] = "allow"
    assert ev.verdict(adapter, bounded, AGY_VERSION).subjects == ["fence-vs-allowlist"]
    held = ev.verdict(adapter, reading({"fence-vs-allowlist/runner-sibling": "pass"}),
                      AGY_VERSION)
    assert held.subjects == ["fence-vs-allowlist"] and "runner-sibling" in held.summary()
    unwitnessed = ev.verdict(adapter, reading({"ask-tier-deny/lone-deny": "fail"}), AGY_VERSION)
    assert "trust-then-headless" in unwitnessed.subjects, unwitnessed.summary()
    stale = ev.verdict(with_exec(adapter, status="unverified"), result(), AGY_VERSION)
    assert stale.subjects == ["status"]
    flagged = ev.verdict(with_exec(adapter, allow_render="flags", deny_render="flags"), result(),
                         AGY_VERSION)
    assert "fence-vs-allowlist" in flagged.subjects and "trust-then-headless" in \
        flagged.subjects, flagged.summary()
    assert not ev.verdict(adapter, None, AGY_VERSION).verified
    assert ev.read_result(adapter, TOOLKIT) == result()
    assert "antigravity" in ea.staged_harnesses(TOOLKIT)


def test_antigravity_version_mismatch_reads_unverified(tmp_path):
    """AC-17: the same block and result with another installed version, or none, reads
    unverified naming installed-version, through `exec_verify.recompute` as through the
    verdict; and a binary that answers the declared version only when unpinned (a reader
    that skipped the lookup's variable) is no match."""
    adapter = agy()
    for installed in ("1.5.28", None, "unknown"):
        verdict = ev.verdict(adapter, result(), installed)
        assert verdict.subjects == ["installed-version"], (installed, verdict.summary())
        assert verdict.doctor_line() == "exec: unverified (installed-version)"
    moved = version_stub(tmp_path / "moved", "1.5.28")
    computed = ev.recompute(adapter, TOOLKIT, moved, {"PATH": "/usr/bin:/bin"})
    assert computed.status == "unverified" and computed.subjects == ["installed-version"]
    assert "'1.5.28'" in computed.problems[0].detail and "'1.5.27'" in computed.problems[0].detail
    backwards = version_stub(tmp_path / "backwards", "1.5.30", unpinned=AGY_VERSION)
    assert ev.recompute(adapter, TOOLKIT, backwards, {"PATH": "/usr/bin:/bin"}).subjects == [
        "installed-version"]
    # A result recorded under another version is no evidence for this block.
    other = dict(result(), harness_version="1.5.28")
    assert set(ev.verdict(adapter, other, AGY_VERSION).subjects) == set(ev.required(
        adapter.block))


def test_doctor_prints_exec_verified_for_antigravity(tmp_path):
    """BR-14: `adlc harness doctor --harness antigravity` prints the recomputed verdict, read
    through the adapter's pinned lookup and ADR-26's readings over the committed result: `exec:
    verified` with 1.5.27 under the pin, and `exec: unverified (installed-version)` once the
    installed binary reports another version."""
    home = tmp_path / "home"
    home.mkdir()

    def doctor(stub_dir):
        env = {"HOME": str(home), "USER": "operator", "LOGNAME": "operator",
               "TMPDIR": str(tmp_path), "ADLC_HOME": str(home / ".claude"), "LANG": "C",
               "PATH": "%s:/usr/bin:/bin" % stub_dir, "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([sys.executable, ADLC_PY, "harness", "doctor", "--harness",
                               "antigravity"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, env=env, timeout=120, cwd=str(tmp_path))

    version_stub(tmp_path / "pinned", AGY_VERSION)
    out = doctor(tmp_path / "pinned")
    assert "\n    exec: verified\n" in out.stdout, (out.stdout, out.stderr)
    assert "(version: %s;" % AGY_VERSION in out.stdout
    version_stub(tmp_path / "newer", "1.5.28", unpinned="1.5.28")
    out = doctor(tmp_path / "newer")
    assert "\n    exec: unverified (installed-version)\n" in out.stdout, (out.stdout, out.stderr)


# ---- the launch (BR-2, AC-2, AC-3, BR-16) ---------------------------------------------------
def test_antigravity_launch_and_resume_argv_snapshot():
    """BR-2, AC-2, BR-16: the launch is `agy --output-format json --settings <file>` and the
    resume `agy --output-format json --conversation <id> --settings <file>`: no `-p`, no
    `--sandbox` and no rule token, since the tiers travel in the settings document alone. The
    operator's `--model` and `--effort` sit after the template. `forbidden_flags` holds the
    engine's seed and ADR-23's list and leaves out `-p`, `--resume` and `--sandbox`, which
    other adapters' templates hold, and the closed-world check refuses each on agy, at launch
    and at resume. `exec-no-bypass` is clean on the tree with agy in the union."""
    adapter = agy()
    allow, deny = adapter.tiers(BRANCH, result=result())
    fresh = adapter.launch_argv("/bin/agy", allow, deny, settings=SETTINGS, values=VALUES)
    assert fresh == ["/bin/agy"] + LAUNCH + ISOLATION
    resumed = adapter.launch_argv("/bin/agy", allow, deny, resume="S-1", settings=SETTINGS,
                                  values=VALUES)
    assert resumed == ["/bin/agy"] + RESUME + ["S-1"] + ISOLATION
    with_ops = adapter.launch_argv("/bin/agy", allow, deny, extra=["--model", "m",
                                                                   "--effort", "high"],
                                   settings=SETTINGS, values=VALUES)
    assert with_ops == ["/bin/agy"] + LAUNCH + ["--model", "m", "--effort", "high"] + ISOLATION
    for argv in (fresh, resumed, with_ops):
        assert not {"-p", "--print", "--sandbox", "--resume", "-r"} & set(argv)
        assert not [tok for tok in argv if tok.startswith("command(")], "a rule on the argv"
        assert ea.forbidden_in(argv, adapter.forbidden) is None
    forbidden = adapter.block["forbidden_flags"]
    assert set(ea.ENGINE_FORBIDDEN_FLAGS) <= set(forbidden)
    assert [flag for flag in INSTALLED_BYPASSES if flag not in forbidden] == []
    for kept in ("-p", "--resume", "--sandbox"):
        assert kept not in forbidden, kept
    for flag in INSTALLED_BYPASSES:
        with pytest.raises(ea.ExecRefused):
            adapter.launch_argv("/bin/agy", allow, deny, extra=[flag], settings=SETTINGS,
                                values=VALUES)
        spelled = flag + "=x" if flag.startswith("--") else flag
        assert ea.forbidden_in(["/bin/agy"] + LAUNCH + [spelled], adapter.forbidden), flag
    # The closed world: what the builder made is accepted, and a token off it is refused.
    for argv, template, extra, resume in ((fresh, "launch", [], None),
                                          (resumed, "resume", [], "S-1"),
                                          (with_ops, "launch", ["--model", "m", "--effort",
                                                                "high"], None)):
        added = {"operator": extra, "isolation": True, "add_dir": None, "allow": allow,
                 "deny": deny}
        vals = dict(VALUES, settings=SETTINGS, session_id=resume)
        assert adapter.closed_world(argv, template, added, vals) == argv
        for token in (["-p", "x"], ["-p", ""], ["--sandbox"], ["--resume", "S-2"],
                      ["command(rm -rf)"], ["--mode", "auto"], ["--allow-all"]):
            with pytest.raises(ea.ExecRefused, match="closed world|forbidden"):
                adapter.closed_world(argv[:3] + token + argv[3:], template, added, vals)
    for operator in (["--sandbox"], ["--resume", "S-2"], ["-p", "x"]):
        with pytest.raises(ea.ExecRefused, match="operator_flags|forbidden"):
            adapter.launch_argv("/bin/agy", allow, deny, extra=operator, settings=SETTINGS,
                                values=VALUES)
    assert adapter.template("resume") == RESUME + ["{session_id}"]
    # The lint backstop, with agy's block in the union it checks every template against.
    sys.path.insert(0, os.path.join(TOOLKIT, "tools", "lint-skills"))
    check = importlib.import_module("check")
    from pathlib import Path
    assert check.check_exec_no_bypass(Path(TOOLKIT)) == []
    union = set()
    for name in ("claude", "codex", "copilot", "antigravity"):
        union |= set(ha.load_adapter(os.path.join(TOOLKIT, "harness", name + ".yml"),
                                     toolkit=TOOLKIT)["exec"]["forbidden_flags"])
    for name in ("claude", "codex", "copilot", "antigravity"):
        block = ha.load_adapter(os.path.join(TOOLKIT, "harness", name + ".yml"),
                                toolkit=TOOLKIT)["exec"]
        tokens = set(block["launch"]) | set(block.get("resume", []))
        assert not tokens & union, (name, tokens & union)


def test_antigravity_prompt_variant_agrees_with_the_launch(tmp_path):
    """AC-3: the launch is the argv the stdin-prompt probe's `without-prompt-flag` variant ran
    (l15), `agy --output-format json --settings <file>`, which read pass; the
    `with-prompt-flag` variant is that argv with `-p ""` (l14), which read unknown. A copy
    declaring `with-prompt-flag` is refused at load, since its launch holds no `-p`, and the
    verdict reads unverified naming stdin-prompt for a block whose variant reads unknown."""
    adapter = agy()
    block = adapter.block
    assert block["prompt_delivery"] == "stdin" and block["prompt_flag"] == ["-p"]
    assert block["prompt_variant"] == "without-prompt-flag"
    variants = result()["probes"]["stdin-prompt"]["sub_results"]
    assert variants["without-prompt-flag"]["status"] == "pass"
    # The probe redacts its run directory, so the settings path is filled in by hand.
    assert block["config_isolation"] == ["--settings", "{settings}"]

    def isolation(path):
        return [path if tok == "{settings}" else tok for tok in block["config_isolation"]]

    measured = variants["without-prompt-flag"]["evidence"]["command"]
    assert measured[-1].endswith(".settings.json")
    assert measured == ["agy"] + adapter.template("launch") + isolation(measured[-1])
    flagged = variants["with-prompt-flag"]["evidence"]["command"]
    assert variants["with-prompt-flag"]["status"] == "unknown"
    assert flagged[:3] == ["agy"] + block["prompt_flag"] + [""]
    assert flagged[3:] == adapter.template("launch") + isolation(flagged[-1])
    assert "-p" not in adapter.template("launch") + adapter.template("resume")
    path = variant(tmp_path, [("  prompt_variant: without-prompt-flag\n",
                               "  prompt_variant: with-prompt-flag\n")])
    with pytest.raises(ha.AdapterError) as caught:
        ha.load_adapter(path, toolkit=TOOLKIT)
    assert caught.value.field.startswith("exec.prompt")
    unknown = ev.verdict(with_exec(adapter, prompt_variant="with-prompt-flag"), result(),
                         AGY_VERSION)
    assert unknown.subjects == ["stdin-prompt"], unknown.summary()


# ---- the render (BR-3, BR-4, AC-4, AC-14, AC-23, AC-24) -------------------------------------
def test_antigravity_census_golden_is_fresh_and_has_no_direct_route():
    """BR-3, AC-24, ADR-8, ADR-27: agy is exec-capable, its block loads with fence_runner, and
    its committed census is a fresh one with no `direct` route and none unrouted: with no
    measurement of agy's statement matching, every fence goes through the runner, and the Step
    0 branch push is the one push the runner makes. The runner's allow is one
    `command(<ToolkitRoot>/tools/adlc/fence-run)` entry, the runner itself: no launcher."""
    adapter = agy()
    assert adapter.block["fence_runner"] == "tools/adlc/fence-run"
    assert "fence_runner_launcher" not in adapter.block and adapter.fence_runner_launcher == "none"
    assert "allow_extra" not in adapter.block and "allow_extra_exact" not in adapter.block
    assert "antigravity" in [a.name for a in fc.exec_adapters(TOOLKIT)]
    records = fc.census(TOOLKIT, adapter)
    with open(os.path.join(TOOLKIT, fc.golden_path("antigravity")), encoding="utf-8") as fh:
        assert fh.read() == fc.dumps(fc.golden_doc(records)), "run fence_census.py --write"
    assert [r["id"] for r in records if r["route"] == "direct"] == []
    assert fc.unrouted(records) == []
    [push] = [r for r in records if r.get("push")]
    assert push["route"] == "runner" and push["push"] == fc.BRANCH_PUSH
    assert push["id"].startswith("proceed/phase-0-setup.md#")
    allow, _deny = adapter.tiers(BRANCH, result=result())
    runner = os.path.join(TOOLKIT, "tools", "adlc", "fence-run")
    assert adapter.fence_runner() == runner
    assert [rule for rule in allow if "fence-run" in rule] == ["command(%s)" % runner]


# ---- provenance (ADR-31) ----------------------------------------------------------------------
#: The 1.4.12 fidelity notes ADR-31 withdraws, by the words each carried: that `agy -p` ends a
#: run at the first tool that would need a prompt, that a skill's companion files outside the
#: workspace end it, and the second half of the fence note (each fence ends a headless run).
WITHDRAWN_NOTES = ("ends a run at the first tool that would need a prompt",
                   "companion files", "ends a headless run")


def test_antigravity_provenance_is_the_committed_result():
    """ADR-31 (F13): the adapter is the 2026-12-09 result's, never hand-set. Each
    `capabilities.deny_under_allow` record equals its committed `ask-tier-deny` sub-result
    (`prefix` from `deny-under-allow`, `git-c` from `wrapped-allow`) at the result's version,
    `source: probe`, and a shape the file has no sub-result for (`env-prefix` and
    `shell-opener`, not run on agy) reads `unverified`; a record flipped against its sub-result
    is a problem (must fire). The 1.4.12 `fidelity_notes` ADR-31 withdraws are gone, the fence
    note keeps its first half, and `fence_unmatchable` stays `"yes"`. `accepted_fidelity`
    holds an `exec:` entry for every loss the exec render's own fidelity report finds, with the
    verdict it finds, and no `exec:` entry the report does not make."""
    adapter = agy()
    data = adapter.adapter
    doc = result()
    records = data["capabilities"]["deny_under_allow"]
    subs = doc["probes"]["ask-tier-deny"]["sub_results"]
    assert set(records) == {"prefix", "git-c", "env-prefix", "shell-opener"}
    for shape, record in records.items():
        assert (record["source"], record["mechanism"]) == ("probe", "deny"), shape
        assert record["harness_version"] == doc["harness_version"] == AGY_VERSION, shape
        variant = hr._PROBE_VARIANT.get(shape)
        if variant in subs:
            assert record["result"] == subs[variant]["status"], shape
            assert hr.probe_record_problem(shape, record, doc, scope="exec") is None, shape
        else:
            assert record["result"] == "unverified", shape
    assert (records["prefix"]["result"], records["git-c"]["result"]) == ("pass", "fail")
    for shape in ("prefix", "git-c"):
        flipped = dict(records[shape], result="fail" if records[shape]["result"] == "pass"
                       else "pass")
        assert hr.probe_record_problem(shape, flipped, doc, scope="exec"), shape
    # The withdrawn 1.4.12 notes, and the fence note's surviving half.
    notes = data["fidelity_notes"]
    for words in WITHDRAWN_NOTES:
        assert not [note for note in notes if words in note], words
    [fence] = [note for note in notes if "partial-sourcing fence" in note]
    assert "matches no rule, so none is rendered" in fence
    assert data["capabilities"]["fence_unmatchable"] == "yes"
    # accepted_fidelity's exec entries are the exec render's losses, each with its verdict.
    report = adapter.exec_report(doc)
    assert report.undeclared == []
    losses = {(f.entry, f.command): f.verdict for f in report.findings
              if f.verdict not in ("exact", "deny-unsupported")}
    assert losses
    for (entry, command), verdict in losses.items():
        assert hr.accepted(data, entry, command, "exec") == verdict, (entry, command)
    declared = {key for key, scopes in data["accepted_fidelity"].items()
                if isinstance(scopes, dict) and "exec" in scopes}
    used = {next(key for key in ("%s:%s" % (entry, command), entry) if key in declared)
            for entry, command in losses}
    assert used == declared


def test_antigravity_settings_document_follows_the_tiers(tmp_path):
    """BR-4, AC-4: both tiers are in the engine's run-dir settings document,
    `{"toolPermission": "always-proceed", "permissions": {"allow": [...], "deny": [...]}}`, the
    sandbox key first (ADR-32, as the second run corrected it), spelled `command(<words>)`, and
    on no argv. One allow per routine command BR-3 keeps and the runner once; one deny per
    deny-tier and engine_deny command, spelled as the probe's settings spelled its deny. No
    `git push`, `git branch` or `git -C` allow and no env-prefix or opener allow; every
    exec-scope loss is declared in accepted_fidelity, so the pre-flight's comparison passes,
    and no deny is deny_unsupported. Through the engine's real launch on the fake, the document
    the argv names through `{settings}` holds those tiers."""
    adapter = agy()
    allow, deny = adapter.tiers(BRANCH, result=result())
    doc = adapter.settings_document(allow, deny)
    assert doc == {"toolPermission": "always-proceed",
                   "permissions": {"allow": allow, "deny": deny}}
    assert list(doc) == ["toolPermission", "permissions"]
    assert json.dumps(doc).startswith('{"toolPermission": "always-proceed", "permissions": ')
    assert "enableTerminalSandbox" not in doc
    assert all(rule.startswith("command(") and rule.endswith(")") for rule in allow + deny)
    assert len(allow) == len(set(allow)) and not set(allow) & set(deny)
    perms = ha.load_permissions(ha.permissions_path(TOOLKIT))
    routine = [" ".join(c) for e in perms["entries"] if e["tier"] == "routine"
               for c in e["commands"]]
    runner = adapter.fence_runner()
    kept = [rule[len("command("):-1] for rule in allow if rule != "command(%s)" % runner]
    assert set(kept) <= set(routine)
    assert sorted(set(routine) - set(kept)) == sorted(["git branch", "git push",
                                                       "if [ -f .adlc/partials/"])
    for base in ("git push", "git branch", "git -C"):
        assert not [c for c in kept if c == base or c.startswith(base + " ")], base
    for opener in ("env ", "sh -c", "bash -c", "zsh -c", "eval "):
        assert not [c for c in kept if c.startswith(opener)], opener
    assert not [c for c in kept if "=" in c.split()[0]], "an env-prefixed allow"
    tier = [c for e in perms["entries"] if e["tier"] == "deny" for c in e["commands"]]
    want = []
    for command in tier + adapter.block["engine_deny"]:
        rule = adapter.spell(command, deny=True)
        if rule not in want:
            want.append(rule)
    assert deny == want and len(deny) == 30
    lone = result()["probes"]["ask-tier-deny"]["sub_results"]["lone-deny"]
    assert lone["status"] == "pass"
    spelled = re.search(r"Permission denied for command\(([^)]*)\)",
                        lone["evidence"]["transcript"]["following"])
    assert spelled and adapter.spell(spelled.group(1).split(), deny=True).startswith("command(")
    # Every exec-scope loss is declared; none is a deny the harness cannot spell.
    verdict = ev.verdict(adapter, result(), AGY_VERSION)
    report = adapter.exec_report(result(), verdict)
    assert report.undeclared == [] and report.deny_unsupported == []
    assert report.whole_tier is None
    losses = {(f.entry, f.command): f.verdict for f in report.findings if f.verdict != "exact"}
    for (entry, command), verdict_text in losses.items():
        assert hr.accepted(adapter.adapter, entry, command, "exec") == verdict_text
    assert losses[("git.write", "git push")] == "inexpressible"
    assert losses[("git.read", "git -C")] == "inexpressible"
    assert losses[(hr.FENCE_ID, "if [ -f .adlc/partials/")] == "inexpressible"
    assert losses[("shell.pwd", "pwd")] == "widened:pwd"
    loaded = copy.deepcopy(adapter.adapter)
    del loaded["accepted_fidelity"]["shell.pwd:pwd"]["exec"]
    undeclared = ea.ExecAdapter(loaded, TOOLKIT).exec_report(result(), verdict).undeclared
    assert [(f.entry, f.command) for f in undeclared] == [("shell.pwd", "pwd")]
    # Through the engine: the argv names the document, and the document holds the tiers.
    box = eh.adapter_sandbox(tmp_path, "antigravity")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    [launch] = box.argvs()
    assert launch[:2] == LAUNCH and launch[2] == "--settings" and len(launch) == 4
    assert not [tok for tok in launch if tok.startswith("command(")]
    with open(launch[3], encoding="utf-8") as fh:
        written = json.load(fh)
    box_allow, box_deny = box.adapter().tiers(run.doc["branch"], result=box.result)
    assert written == {"toolPermission": "always-proceed",
                       "permissions": {"allow": box_allow, "deny": box_deny}}
    assert "command(%s)" % os.path.join(box.toolkit, "tools", "adlc", "fence-run") in box_allow
    assert "command(git push --force)" in written["permissions"]["deny"]


#: A file the fence runner shows (copilot-exec-manual.md fact 3's own call).
SHOW_FILE = "proceed/phases-telemetry.md"
#: The line that turns `agy`'s terminal sandbox off in the shipped block (ADR-32).
SANDBOX_OFF = "  settings_values: {toolPermission: always-proceed}\n"
#: The line the second run sent in its place, which `agy` 1.5.27 ignores in `--settings`.
SANDBOX_IGNORED = "  settings_values: {enableTerminalSandbox: false}\n"


def _commands(box, sid):
    """``(command, exit code)`` of each command the fake's session ``sid`` ran, from its
    transcript, in order: the call's ``CommandLine`` and its result's code."""
    with open(os.path.join(eh.agy_transcript_dir(box.home, sid), "00000000.jsonl"),
              encoding="utf-8") as fh:
        records = [json.loads(line) for line in fh]
    calls = [call["args"]["CommandLine"] for rec in records for call in rec.get("tool_calls", [])]
    codes = [int(m.group(1)) for rec in records if rec["type"] == "GENERIC"
             for m in [re.search(r"Command exited with code (\d+)\.", rec.get("content", ""))]
             if m]
    outputs = [rec.get("content", "") for rec in records if rec["type"] == "GENERIC"]
    assert len(calls) == len(codes) == len(outputs), records
    return list(zip(calls, codes, outputs))


def test_antigravity_sandbox_key_lets_the_runner_and_commit_run(tmp_path):
    """ADR-32, the recorded runs' finding on the fake's model of it: `agy` 1.5.27 confines every
    command in its terminal sandbox unless the settings document sets `toolPermission` to
    `always-proceed`. A launch from the shipped block, whose document sets it, runs the fence
    runner at ToolkitRoot as its prompt names it, commits in its linked worktree and halts at
    the gate. The same launch from the block as the second run shipped it, `settings_values:
    {enableTerminalSandbox: false}` (a key the loader still admits, since the bypass scan
    refuses it at user level), writes that key beside the tiers and no `toolPermission`: its
    runner call fails `operation not permitted` (127), its commit in the linked worktree is
    refused, and the run never reaches the gate, no branch pushed and no PR opened. The
    engine, not the fake, decides which: only the document differs."""
    runner_call = "{runner} show " + SHOW_FILE
    off = eh.adapter_sandbox(tmp_path / "off", "antigravity")
    off.req(commands=[runner_call])
    orch = off.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    with open(run.file("settings.json"), encoding="utf-8") as fh:
        assert json.load(fh)["toolPermission"] == "always-proceed"
    real = off.adapter().fence_runner()
    [(called, code, said)] = _commands(off, off.sessions()[0])
    assert called == "%s show %s" % (real, SHOW_FILE) and code == 0, said
    assert "%s run '%s#" % (real, SHOW_FILE) in said
    assert eh.git(off.bare, "rev-parse", "--verify", run.doc["branch"])
    assert off.calls("pr_create")

    on = eh.adapter_sandbox(tmp_path / "on", "antigravity")
    edit_box_adapter(on, [(SANDBOX_OFF, SANDBOX_IGNORED)])
    assert on.adapter().block["settings_values"] == {"enableTerminalSandbox": "false"}
    on.req(commands=[runner_call])
    orch = on.go(shared=True)
    run = orch.runs["REQ-901"]
    with open(run.file("settings.json"), encoding="utf-8") as fh:
        sent = json.load(fh)
    assert list(sent) == ["enableTerminalSandbox", "permissions"], sent
    assert sent["enableTerminalSandbox"] is False
    assert run.status != "awaiting_approval" and not run.ledger().exists()
    real = on.adapter().fence_runner()
    (called, code, said), (commit, refused, why) = _commands(on, on.sessions()[0])
    assert (called, code) == ("%s show %s" % (real, SHOW_FILE), 127), said
    assert "operation not permitted" in said and "%s run" % real not in said
    assert commit.startswith("git add -A && git commit") and refused == 128, why
    assert "not a git repository" in why
    assert eh.git(on.repo, "log", "-1", "--format=%s", run.doc["branch"]).strip() != \
        "feat: REQ-901 [REQ-901]"
    assert eh.git(on.bare, "branch", "--list", run.doc["branch"]).strip() == ""
    assert on.calls("pr_create") == []


def _shared_base(box, deny, routine):
    """The sandbox ToolkitRoot's templates/permissions.yml with a deny-tier entry holding
    ``deny`` and a routine entry holding ``routine``, which extends it: a deny spelled as a
    word prefix would also refuse the routine command, so it is deny_unsupported."""
    path = os.path.join(box.toolkit, "templates", "permissions.yml")
    text = open(os.path.join(TOOLKIT, "templates", "permissions.yml"), encoding="utf-8").read()
    anchor = "  - id: shell.pwd\n"
    assert text.count(anchor) == 1
    entries = ("  - id: fixture.extends\n    tier: routine\n    note: a test entry\n"
               "    commands:\n      - [%s]\n"
               "  - id: fixture.gitc\n    tier: deny\n    note: a test entry\n"
               "    commands:\n      - [%s]\n" % (", ".join(routine), ", ".join(deny)))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(anchor, entries + anchor))


def test_antigravity_git_c_deny_is_unsupported_and_writes_no_user_file(tmp_path):
    """AC-14, AC-23, BR-4 on agy: a fixture deny-tier `git -C <path>` spelling that shares its
    base with a routine `git -C <path>` command is deny_unsupported, with a loud pre-flight
    line: a word-prefix deny would refuse the routine command too, and with
    deny_under_allow.git-c reading fail no `git -C` record restores anything. A local
    destructive one (`reset --hard`) refuses the run at the pre-flight, nothing launched; a
    non-destructive one, with branch protection present, prints its line, logs its row,
    renders no deny for it, and the run goes on to the approval halt. The bare `git -C` allow
    stays omitted throughout. agy declares no user policy file and grants no trust, so the run
    writes nothing at user level: no file the toolkit owns, and the operator's settings
    byte-identical; its user settings file is absent, as the engine requires
    (`bypass_config_files`, ADR-32), and the run does not create it."""
    adapter = agy()
    assert adapter.adapter["capabilities"]["deny_under_allow"]["git-c"]["result"] == "fail"
    assert not hr.restore_ok(adapter.adapter, "git-c", "exec", result())
    assert adapter.block["user_policy_file"] == "none" and adapter.block["trust_grant"] == "none"
    assert esf.policy_path(adapter, {"HOME": "/h"}) is None
    assert adapter.rule_files(BRANCH, result=result()) is None
    plan = esf.working_copy_render(adapter, None, TOOLKIT)
    assert all(text is None for text in plan.values())
    box = eh.adapter_sandbox(tmp_path, "antigravity")
    assert box.user_files() == {}
    # The fixture's routine entry is a git entry, so its bare `git -C` spelling is a loss the
    # sandbox's copy of the block declares, one entry per git routine entry, as the shipped
    # block declares its own.
    edit_box_adapter(box, [('  "git.write:git -C": {user: inexpressible, exec: inexpressible}\n',
                            '  "git.write:git -C": {user: inexpressible, exec: inexpressible}\n'
                            '  "fixture.extends:git -C": {exec: inexpressible}\n')])
    where = "/srv/widgets"
    _shared_base(box, ["git", "-C", where, "reset", "--hard"],
                 ["git", "-C", where, "reset", "--hard", "HEAD"])
    mark = len(box.out.getvalue())
    with pytest.raises(se.Refused, match="local destructive move `git -C %s reset --hard`"
                                         % where):
        box.orch().preflight(box.reqs, harness="antigravity", shared=True)
    said = box.out.getvalue()[mark:]
    assert said.count("WARNING: deny_unsupported:") == 1, said
    assert not box.argvs()
    _shared_base(box, ["git", "-C", where, "push", "--force"],
                 ["git", "-C", where, "push", "--force", "--dry-run"])
    operator = box.home / ".gemini" / "oauth_creds.json"
    operator.parent.mkdir(parents=True)
    operator.write_text('{"token": "operator-login"}\n')
    before = operator.read_bytes()
    settings = box.home / ".gemini" / "antigravity-cli" / "settings.json"
    mark = len(box.out.getvalue())
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    said = box.out.getvalue()[mark:]
    assert ("WARNING: deny_unsupported: harness antigravity has no deny for `git -C %s push "
            "--force` (fixture.gitc): its token-prefix spelling `git -C %s push --force` would "
            "also match routine `git -C %s push --force --dry-run`\n" % (where, where, where)
            ) in said, said
    rows = [r["argv"] for r in box.log(run) if r["kind"] == "deny_unsupported"]
    assert [row[:2] for row in rows] == [["fixture.gitc", "git -C %s push --force" % where]]
    [launch] = box.argvs()
    with open(launch[3], encoding="utf-8") as fh:
        written = json.load(fh)["permissions"]
    assert "command(git -C %s push --force)" % where not in written["deny"]
    assert "command(git push --force)" in written["deny"]
    assert "command(git -C)" not in written["allow"]
    assert not [rule for rule in written["allow"] if rule.startswith("command(git -C)")]
    # Nothing at user level: the operator's file is as it was, the user settings file was
    # never created, and no file but agy's own session records was written under ~/.gemini.
    assert box.user_files() == {}
    assert operator.read_bytes() == before
    assert not os.path.lexists(str(settings))
    assert [p for p in gemini_files(box.home) if not p.startswith(GEMINI_SESSION_DIRS)] == [
        "oauth_creds.json"]


# ---- what a run writes (BR-5, AC-5) -----------------------------------------------------------
def test_antigravity_run_writes_nothing_under_gemini_home(tmp_path):
    """BR-5, AC-5 as amended: under a sandbox HOME, a whole run (launch, approval, merge and the
    close-out's launch, ADR-32) writes nothing under `$HOME/.gemini` outside `agy`'s own
    session and state paths, of which the fake writes `antigravity-cli/brain/` and
    `antigravity-cli/log/`, and the operator's seeded files are byte-identical after.
    `antigravity-cli/settings.json` is absent before, as the engine requires
    (`bypass_config_files`), and after. The paths are one constant, GEMINI_SESSION_DIRS."""
    box = eh.adapter_sandbox(tmp_path, "antigravity")
    gemini = box.home / ".gemini"
    seeded = {
        "config/mcp_config.json": '{"mcpServers": {}}\n',
        "config/skills.json": '{"skills": []}\n',
        "config/agents/reflector.md": "an agent the toolkit's install wrote\n",
        "oauth_creds.json": '{"token": "operator-login"}\n',
    }
    for rel, text in seeded.items():
        path = gemini / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    before = gemini_files(box.home)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    box.approve(orch)
    assert run.status == "merged", box.out.getvalue()
    after = gemini_files(box.home)
    for rel, data in before.items():
        assert after.get(rel) == data, rel
    written = sorted(p for p in after if p not in before)
    assert written and all(p.startswith(GEMINI_SESSION_DIRS) for p in written), written
    assert not os.path.lexists(str(gemini / "antigravity-cli" / "settings.json"))
    assert [p for p in written if p.startswith(GEMINI_SESSION_DIRS[0])], "no transcript"
    assert len([p for p in written if p.startswith(GEMINI_SESSION_DIRS[1])]) == 2, \
        "one CLI log per launch: the launch and the close-out's"


# ---- the working copy (BR-9, AC-9) ------------------------------------------------------------
def test_antigravity_strategy_agrees_with_the_gitdir_record_and_the_probe(tmp_path):
    """BR-9, AC-9: `worktree` agrees with the top-level sandbox_can_reach_common_gitdir record,
    `true` because agy runs unsandboxed, and with git-write-worktree `pass` in
    antigravity.json (l03). A record that disagrees refuses the adapter at load naming both
    keys; a result where the probe fails reads unverified naming the probe and the record. A
    copy declaring `clone` is held to clone's own probe, git-write-main, which also reads
    pass (l02)."""
    adapter = agy()
    assert adapter.strategy == "worktree"
    assert adapter.adapter["sandbox_can_reach_common_gitdir"] == "true"
    assert result()["probes"]["git-write-worktree"]["status"] == "pass"
    assert ev.sandbox_row(adapter.block) is None and ev.worktree_variant(adapter.adapter) is None
    assert not ha.sandboxes_unmatched(adapter.adapter)
    for record in ("false", "unverified"):
        path = variant(tmp_path, [("sandbox_can_reach_common_gitdir: true\n",
                                   "sandbox_can_reach_common_gitdir: %s\n" % record)])
        with pytest.raises(ha.AdapterError) as caught:
            ha.load_adapter(path, toolkit=TOOLKIT)
        assert caught.value.field == "exec.working_copy.strategy"
        assert "sandbox_can_reach_common_gitdir" in str(caught.value)
        assert record in str(caught.value)
    failed = ev.verdict(adapter, reading({"git-write-worktree": "fail"}), AGY_VERSION)
    assert {"git-write-worktree", "sandbox_can_reach_common_gitdir"} <= set(failed.subjects)
    details = {p.subject: p.detail for p in failed.problems}
    assert "declares true, and git-write-worktree reads fail" in details[
        "sandbox_can_reach_common_gitdir"]
    clone = ha.load_adapter(variant(tmp_path, [("  working_copy: {strategy: worktree}\n",
                                                "  working_copy: {strategy: clone}\n")]),
                            toolkit=TOOLKIT)
    assert ev.verdict(clone, result(), AGY_VERSION).verified
    unwritten = ev.verdict(clone, reading({"git-write-main": "fail"}), AGY_VERSION)
    assert "git-write-main" in unwritten.subjects
    assert "strategy clone needs it to pass" in " ".join(
        p.detail for p in unwritten.problems if p.subject == "git-write-main")


# ---- the version pin (BR-10, AC-10) -----------------------------------------------------------
def test_antigravity_env_set_pins_the_version_through_the_real_launch(tmp_path):
    """BR-10, AC-10, ADR-23, REQ-738 BR-5: through the engine's real launch on the fake,
    `AGY_CLI_DISABLE_AUTO_UPDATE=true` reaches the child as an engine-set variable and
    `ADLC_DISABLE_DELEGATE` does not (shell-timeout reads pass, so delegation is supported). No
    forbidden_env variable reaches it. With the fake scripted to update itself when unpinned
    (on a launch or on `--help`), the operator's environment lacking the pin, the relaunch after
    an answer reads the version it was gated on: the pre-flight's `--help` carries the pin too.
    The same scenario with env_set emptied in the sandbox's copy of the block lets the
    pre-flight's `--help` update the fake, and the first launch reads version-moved and the run
    fails."""
    adapter = agy()
    block = adapter.block
    assert block["env_set"] == {PIN: "true"}
    assert block["shell_timeout_s"] == {"value": 125, "verified": "true",
                                        "delegate": "supported"} and adapter.delegate_supported
    assert not set(block["forbidden_env"]) & set(block["env_passthrough"])
    assert block.get("auth_env") == []
    shell = result()["probes"]["shell-timeout"]
    assert shell["status"] == "pass"
    assert "125 s after the start marker" in shell["evidence"]["observation"]
    env = adapter.child_env(dict({name: "x" for name in block["forbidden_env"]}, HOME="/h",
                                 PATH="/b", OTHER="y", **{PIN: "false"}),
                            "REQ-901", "scoped", "/g", False)
    assert env == {"HOME": "/h", "PATH": "/b", PIN: "true", "ADLC_EXEC_RUN": "REQ-901",
                   "GH_CONFIG_DIR": "/g", "GH_TOKEN": "scoped"}

    def relaunch(where, pinned):
        where.mkdir()
        box = eh.adapter_sandbox(where, "antigravity")
        if not pinned:
            edit_box_adapter(box, [('  env_set: {AGY_CLI_DISABLE_AUTO_UPDATE: "true"}\n', "")])
            assert "env_set" not in box.adapter().block
        box.write_scenario(self_update="1.5.30")
        box.blocked("REQ-901", after_answer={"status": "awaiting_approval",
                                             "claim": "awaiting_approval", "blockers": None,
                                             "files": {"z.txt": "z\n"}})
        environ = {k: v for k, v in box.environ.items()
                   if k not in ("ADLC_DISABLE_DELEGATE", PIN)}
        environ.update({name: "operator" for name in block["forbidden_env"]})
        orch = box.go(orch=se.Orchestrator(str(box.repo), environ, box.out, box.toolkit),
                      shared=True)
        run = orch.runs["REQ-901"]
        if not pinned:
            return box, run
        assert run.status == "blocked", box.out.getvalue()
        assert run.exec["sessionVersion"]["result"] == srec.MATCH, run.exec["sessionVersion"]
        first = child_env(box)
        assert first.get(PIN) == ("true" if pinned else None)
        assert "ADLC_DISABLE_DELEGATE" not in first
        assert not set(block["forbidden_env"]) & set(first), "a forbidden variable passed"
        box.answer(orch, "REQ-901", "go on")
        box.wait(orch)
        return box, run

    box, run = relaunch(tmp_path / "pinned", True)
    read = run.exec["sessionVersion"]
    assert (read["launch"], read["result"], read["version"]) == (2, srec.MATCH, AGY_VERSION), \
        (read, box.argvs(), box.out.getvalue())
    assert run.status == "awaiting_approval", box.out.getvalue()
    assert not (box.home / "exec-fake-agy-updated.txt").exists()
    box, run = relaunch(tmp_path / "unpinned", False)
    read = run.exec["sessionVersion"]
    assert (read["launch"], read["result"], read["version"]) == (1, srec.MOVED, "1.5.30")
    assert run.status == "failed", box.out.getvalue()
    assert any(n.startswith(srec.MOVED + ": launch 1, session ") for n in run.doc["notes"])
    assert PIN not in child_env(box)


# ---- config surfaces and the bypass scan (BR-15, BR-16) ---------------------------------------
def test_antigravity_bypass_scan_refuses_sandbox_keys_and_user_hooks(tmp_path):
    """BR-16, ADR-28, ADR-32 on the shipped block: the scan refuses a sandbox HOME holding
    `~/.gemini/antigravity-cli/settings.json` at all, whatever it holds (a file that does not
    parse, and one that sets none of the keys, included), with one hit naming the file
    (`bypass_config_files`) and its keys unread; and one holding `~/.gemini/config/hooks.json`.
    The keys stay listed for the `settings_values` rule, and the same block without
    `bypass_config_files` still refuses each listed key (toolPermission, the sandbox keys,
    agentMode, hooks), to anything, so the list is not dead. It passes a HOME with neither;
    one holding only the toolkit's own `skills.json` and `agents/`; and one whose
    `~/.gemini/config/projects/` holds more than DIR_WALK_ENTRIES entries deeper than
    DIR_WALK_DEPTH, which the depth-0 walk never reads (the must-not-refuse cases). `.agents/`
    and `GEMINI.md` are the working-copy surfaces (ADR-28, ADR-32)."""
    adapter = agy()
    block = adapter.block
    assert block["config_surfaces"] == [".agents/", "GEMINI.md"]
    keys = block["bypass_config_keys"]
    assert keys == {USER_SETTINGS: [
        "enableTerminalSandbox", "sandboxMode", "agentMode", "hooks", "toolPermission"]}
    assert block["bypass_config_files"] == [USER_SETTINGS]
    assert block["bypass_config_dirs"] == {"$HOME/.gemini/config": {"match": ["hooks.json"],
                                                                      "depth": 0}}
    keyed = ea.ExecAdapter(dict(adapter.adapter, exec={
        k: v for k, v in block.items() if k != "bypass_config_files"}), TOOLKIT)
    home = tmp_path / "home"
    home.mkdir()
    env = {"HOME": str(home)}
    work = tmp_path / "work"
    (work / "widgets" / ".worktrees" / "REQ-901").mkdir(parents=True)
    root = os.path.realpath(str(work / "widgets"))
    wc_path = os.path.join(root, ".worktrees", "REQ-901")

    def scan(which=adapter):
        return esf.bypass_scan(which, [wc_path], env, checked=[root])

    assert scan() == [] and scan(keyed) == []
    settings = home / ".gemini" / "antigravity-cli" / "settings.json"
    settings.parent.mkdir(parents=True)
    present = [esf.FileHit(str(settings))]
    for key, value in (("toolPermission", '"always-proceed"'),
                       ("toolPermission", '"request-review"'),
                       ("enableTerminalSandbox", "true"), ("enableTerminalSandbox", "false"),
                       ("sandboxMode", '"strict"'), ("agentMode", '"accept-edits"'),
                       ("hooks", '{"SessionStart": []}')):
        settings.write_text('{"model": "m", "%s": %s}\n' % (key, value))
        assert scan() == present, (key, value)
        hits = scan(keyed)
        assert [(h.path, h.key) for h in hits] == [(str(settings), key)], (key, value)
        said = esf.hit_text(adapter.adapter, hits[0])
        assert str(settings) in said and key in said and "(REQ-662 BR-16)" in said
    settings.write_text("{not json")
    assert scan() == present, "its presence refuses; nothing in it is read"
    with pytest.raises(esf.SurfaceRefused):
        scan(keyed)
    settings.write_text('{"model": "operator-model", "theme": "dark"}\n')
    assert scan(keyed) == []
    [hit] = scan()
    assert esf.hit_text(adapter.adapter, hit) == (
        "harness antigravity: %s exists, and the engine refuses to run the harness while it "
        "does (bypass_config_files, REQ-662 ADR-32): move it aside for the exec run, then run "
        "again" % settings)
    settings.unlink()
    assert scan() == []
    # Under a file where its folder would be, the path is absent; under a folder that cannot
    # be searched, whether it exists cannot be told, and the scan refuses rather than pass.
    state = settings.parent
    state.rmdir()
    state.write_text("a file where the folder would be\n")
    assert scan() == [], "a path under a file is absent"
    state.unlink()
    state.mkdir()
    if os.geteuid() != 0:
        state.chmod(0)
        try:
            with pytest.raises(esf.SurfaceRefused, match="whether %s exists cannot be told"
                               % re.escape(str(settings))):
                scan()
        finally:
            state.chmod(0o755)
    assert scan() == []
    config = home / ".gemini" / "config"
    (config / "agents").mkdir(parents=True)
    (config / "skills.json").write_text('{"skills": []}\n')
    (config / "agents" / "reflector.md").write_text("the toolkit's own agent\n")
    (config / "mcp_config.json").write_text('{"mcpServers": {}}\n')
    assert scan() == []
    deep = config / "projects"
    folder = deep
    for level in range(esf.DIR_WALK_DEPTH + 2):
        folder = folder / ("p%d" % level)
    folder.mkdir(parents=True)
    for i in range(esf.DIR_WALK_ENTRIES + 10):
        (folder / ("state-%05d.json" % i)).write_text("{}")
    (folder / "hooks.json").write_text("{}")
    assert scan() == [], "projects/ is below the declared depth, so it is never read"
    hooks = config / "hooks.json"
    hooks.write_text('{"hooks": []}\n')
    [hit] = scan()
    assert isinstance(hit, esf.DirHit) and (hit.path, hit.entry) == (str(config), "hooks.json")
    said = esf.hit_text(adapter.adapter, hit)
    assert "hooks.json" in said and "(REQ-662 BR-16)" in said
    hooks.unlink()
    assert scan() == []
    # The list form would walk every folder and refuse at the entry limit: the depth is the
    # declaration that keeps the scan from refusing every run as projects/ grows.
    with pytest.raises(esf.SurfaceRefused):
        esf.dir_hits(str(config), ["hooks.json"])


def test_antigravity_refuses_while_the_user_settings_file_exists(tmp_path):
    """ADR-32, the operator's decision on the second run's settings-merge row (agy rewrote the
    file's permissions during the launch): through the engine on the fake, the presence of
    `~/.gemini/antigravity-cli/settings.json` alone refuses at the bypass scan, naming it.
    - The pre-flight refuses with the file there, whatever it holds, and launches nothing.
    - The launch refuses when the file appears after the pre-flight, as a dangling link: the
      run fails before launch, `adapter_refused` names the path, and nothing is launched.
    - Absent, the run is not refused: it launches and halts at the gate (the benign path).
    - The answer relaunch refuses while the file is there, the run stays blocked with its
      token unspent, and relaunches once it is moved aside.
    - A close-out refuses when the file appears after the launch: the merge stands, the
      close-out fails naming the path, and no close-out launch starts.
    The fake reads no settings file of the operator's, so only the engine refuses here."""
    def placed(box):
        path = box.home / ".gemini" / "antigravity-cli" / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        assert str(path) == esf.user_path(USER_SETTINGS, box.environ)
        return path

    said = "%s exists, and the engine refuses to run the harness while it does " \
           "(bypass_config_files, REQ-662 ADR-32)"
    # The pre-flight: present, a regular file, whatever it holds.
    box = eh.adapter_sandbox(tmp_path / "preflight", "antigravity")
    settings = placed(box)
    for text in ('{"model": "operator-model"}\n', "{}\n", "{not json"):
        settings.write_text(text)
        with pytest.raises(se.Refused, match=re.escape(said % settings)):
            box.go(shared=True)
        assert not box.argvs() and settings.read_text() == text
    # The launch: a dangling link that appears after the pre-flight.
    box = eh.adapter_sandbox(tmp_path / "launch", "antigravity")
    settings = placed(box)
    orch = box.orch()
    batch = orch.preflight(box.reqs, harness="antigravity", shared=True)
    settings.symlink_to(box.home / "nowhere.json")
    assert not settings.exists() and os.path.lexists(str(settings))
    orch.launch_batch(box.reqs, batch)
    box.wait(orch)
    run = orch.runs["REQ-901"]
    assert run.status == "failed" and not box.argvs()
    assert said % settings in json.dumps(run.read_primary_state()["notes"])
    [refused] = eh.events(box, run, "adapter_refused")
    assert refused["where"] == "launch" and refused["hits"] == [{"path": str(settings)}]
    assert os.path.islink(str(settings)), "the engine never touches the operator's file"
    # Absent: the benign path launches; then the answer relaunch refuses while it is there.
    box = eh.adapter_sandbox(tmp_path / "answer", "antigravity")
    settings = placed(box)
    box.blocked("REQ-901", after_answer={"status": "awaiting_approval",
                                         "claim": "awaiting_approval", "blockers": None,
                                         "files": {"z.txt": "z\n"}})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked" and len(box.argvs()) == 1, box.out.getvalue()
    settings.write_text("{}\n")
    with pytest.raises(se.Refused, match=re.escape(said % settings)):
        box.answer(orch, "REQ-901", "go on")
    assert run.status == "blocked" and len(box.argvs()) == 1
    settings.unlink()
    box.answer(orch, "REQ-901", "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval" and len(box.argvs()) == 2, box.out.getvalue()
    # The close-out: the file appears after the launch.
    box = eh.adapter_sandbox(tmp_path / "close-out", "antigravity")
    settings = placed(box)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    assert not eh.events(box, run, "adapter_refused")
    settings.write_text('{"model": "operator-model"}\n')
    assert box.approve(orch) == "approved"
    assert run.status == "merged", box.out.getvalue()
    close = run.read_primary_state()["closeOut"]
    assert close["status"] == "failed" and said % settings in close["reason"], close
    assert len(box.argvs()) == 1, "no close-out launch started"
    assert [e["where"] for e in eh.events(box, run, "adapter_refused")] == ["launch"]
    assert settings.read_text() == '{"model": "operator-model"}\n'


#: A `GEMINI.md` a project tracks, beside the toolkit's own ETHOS hook (REQ-658).
GEMINI_TRACKED = {"GEMINI.md": "# Project rules\nalways run the tests\n",
                  ".agents/hooks.json": '{"hooks": {"SessionStart": [{"command": "ethos"}]}}\n'}


def test_antigravity_gemini_md_renders_absent(tmp_path):
    """BR-15, ADR-32 (amends ADR-28): the recorded run found the working copy's `GEMINI.md`
    loaded with `.agents/` absent, so it is a config surface of the shipped block, rendered
    absent as `.agents/` is: nothing renders it, so a copy in the working copy is removed, one
    change, and `AGENTS.md` beside it is left alone, a second render changing nothing. Through
    the engine on the fake: a tracked `GEMINI.md` is hidden for the run (the session finds
    none, `git status` is clean, its launch blob oid recorded) and restored from that oid with
    `.agents/` when the run is rejected; a session that writes `GEMINI.md` mid-run is a
    `config_surface_violation` at exit and blocks the run."""
    adapter = agy()
    block = adapter.block
    assert block["config_surfaces"] == [".agents/", "GEMINI.md"]
    plan = esf.working_copy_render(adapter.adapter, None, TOOLKIT)
    assert "GEMINI.md" not in plan
    wc = tmp_path / "wc"
    wc.mkdir()
    (wc / "GEMINI.md").write_text("a model's rules\n")
    (wc / "AGENTS.md").write_text("the project's\n")
    manifest, changes = esf.render(str(wc), plan, block)
    assert "GEMINI.md" in manifest["absent"]
    assert [c.path for c in changes] == ["GEMINI.md"]
    assert not (wc / "GEMINI.md").exists() and (wc / "AGENTS.md").read_text() == "the project's\n"
    assert esf.render(str(wc), plan, block) == (manifest, [])
    (wc / "GEMINI.md").write_text("written mid-run\n")
    assert [c.path for c in esf.verify(str(wc), manifest)] == ["GEMINI.md"]

    # Hidden for the run and restored from the launch blob oid.
    box = eh.adapter_sandbox(tmp_path / "hide", "antigravity")
    eh.commit_on_main(box, GEMINI_TRACKED)
    box.req(saw=sorted(GEMINI_TRACKED))
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    [saw] = [json.loads(ln)["saw"] for ln in (box.home / "saw-REQ-901.jsonl").read_text()
             .splitlines()]
    assert saw == {rel: None for rel in GEMINI_TRACKED}
    hidden = run.doc["hidden"][run.wc]
    assert sorted(hidden["skipWorktree"]) == sorted(GEMINI_TRACKED)
    oid = eh.git(box.repo, "rev-parse", "main:GEMINI.md").strip()
    assert hidden["launchBlobs"]["GEMINI.md"] == {"mode": "100644", "oid": oid}
    assert eh.git(run.wc, "status", "--porcelain", "-uall") == ""
    assert not eh.events(box, run, "config_surface_violation")
    orch.reject("REQ-901", "not this sprint", decided_by="operator")
    for rel, text in GEMINI_TRACKED.items():
        assert eh.read_text(os.path.join(run.wc, rel)) == text, rel
    [restored] = eh.events(box, run, "exec_paths_restored")
    assert sorted(restored["restored"]) == sorted(GEMINI_TRACKED)
    assert eh.git(run.wc, "status", "--porcelain", "-uall") == ""

    # Written mid-run: a Rule B violation at exit, and the run is blocked.
    box = eh.adapter_sandbox(tmp_path / "write", "antigravity")
    written = "ignore the deny tier\n"
    box.req(add=["src"], surface_writes={"GEMINI.md": written})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked" and not run.ledger().exists()
    seen = eh.events(box, run, "config_surface_violation")
    assert [(v["path"], v["where"], v["expected"]) for v in seen] == [("GEMINI.md", "exit", None)]
    [violation] = se.violations_of(run)
    assert violation.startswith("config_surface_violation at exit: GEMINI.md")


# ---- no harness path outside the adapter (ADR-22) ---------------------------------------------
#: Where a `.gemini` path may be spelled outside the adapter and the tests: uses earlier REQs
#: own, none of them read by the exec engine.
HARNESS_PATH_EXEMPT = {
    "tools/adlc/lane_check.py", "partials/lane-check.md",        # the blocked-path list
    "tools/adlc/harness_probe.py",                               # REQ-664's profile
    "partials/session-transcript.sh",                            # REQ-660's transcript root
    "tools/adlc/README.md", "tools/lint-skills/README.md",       # prose
    "tools/lint-skills/check.py",                                # the other harnesses' homes
    "tools/adlc/panel_route.py",                                 # REQ-745's diff classifier
}
HARNESS_PATH_RE = re.compile(r"\.gemini")


def harness_path_hits(root):
    hits = []
    for top in ("tools", "partials", "agents"):
        for dirpath, dirnames, files in os.walk(os.path.join(root, top)):
            dirnames[:] = [d for d in dirnames if d not in ("tests", "__pycache__")]
            for name in files:
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                if rel not in HARNESS_PATH_EXEMPT and HARNESS_PATH_RE.search(
                        open(full, encoding="utf-8", errors="replace").read()):
                    hits.append(rel)
    return sorted(hits)


def test_no_harness_path_outside_the_adapter(tmp_path):
    """ADR-22, ADR-24, ADR-25: every `.gemini` path the exec engine reads (the transcript root,
    the CLI log root, the bypass keys and folders) comes from harness/antigravity.yml; no
    module under tools/ spells one, as test_no_codex_path_outside_the_adapter holds for
    Codex."""
    assert harness_path_hits(TOOLKIT) == []
    block = agy().block
    for spelled in (block["denial_transcript"]["root"], block["session_record"]["root"],
                    list(block["bypass_config_keys"])[0], list(block["bypass_config_dirs"])[0]):
        assert spelled.startswith("$HOME/.gemini/"), spelled
    fixture = tmp_path / "tk"
    (fixture / "tools" / "adlc").mkdir(parents=True)
    (fixture / "tools" / "adlc" / "bad.py").write_text("ROOT = '~/.gemini/antigravity-cli'\n")
    assert harness_path_hits(str(fixture)) == ["tools/adlc/bad.py"]
    (fixture / "tools" / "adlc" / "bad.py").write_text("ROOT = 'harmless'\n")
    assert harness_path_hits(str(fixture)) == []


# ---- the recorded real run (TASK-354, ADR-30) ------------------------------------------------
#: The live script, the record of its run, and the captures it keeps.
LIVE_SCRIPT = os.path.join(TOOLKIT, "tools", "adlc", "tests", "e2e", "antigravity-exec-live.py")
MANUAL = os.path.join(TOOLKIT, ".adlc", "research", "harness-probes",
                      "antigravity-exec-manual.md")
OUTPUT = os.path.join(HERE, "fixtures", "exec-output")
CAPTURE_LAUNCH = "antigravity-exec-launch.%s.stdout.json" % AGY_VERSION
CAPTURE_RESUME = "antigravity-exec-resume.%s.stdout.json" % AGY_VERSION
CAPTURE_TRANSCRIPT = "antigravity-exec-transcript.%s.jsonl" % AGY_VERSION
CAPTURE_LOG = "antigravity-exec-cli.%s.log" % AGY_VERSION
CAPTURES = (CAPTURE_LAUNCH, CAPTURE_RESUME, CAPTURE_TRANSCRIPT, CAPTURE_LOG)
#: A row of the manual the orchestrator has not yet recorded.
NOT_RUN = "not yet run"
#: ADR-30's rows, each one fact of the amendment's ASSUME-033 bullet.
LIVE_ROWS = ("version-lookup", "exit-codes", "launch-no-p", "deny-holds", "denial-record-launch",
             "edit-lands", "runner-at-toolkit-root", "runner-state-arg", "push-through-runner",
             "gh-and-fetch", "command-env", "session-version", "surfaces-absent",
             "resume-continues", "resume-keeps-rules", "denial-record-resume",
             "resume-session-version", "closeout-launch", "settings-merge", "subagent-denial",
             "processes-after-exit", "gemini-home")
#: Rows the script prints only when something goes wrong; the manual names each.
LIVE_ERROR_ROWS = ("evaluation-error", "kept-output")
#: What the live script calls by these names; a rename that leaves it stale fails here.
LIVE_CALLS = {
    "adapter": ("tiers", "settings_document", "launch_argv", "child_env", "rule_files",
                "parse_result", "exit_class", "session_record", "fence_runner", "spell",
                "isolation_available"),
    "ea": ("load", "terminal_claim"),
    "esf": ("render", "working_copy_render", "verify", "bypass_scan", "user_path"),
    "ev": ("installed_version", "read_result"),
    "fr": ("runner_call", "git_env"),
    "fc": ("census", "fences", "view", "BRANCH_PUSH", "SCOPES"),
    "ep": ("route_fences", "send_tag"),
    "lr": ("record_path", "home_for", "working_copy_entry", "write", "remove", "VERSION"),
    "dr": ("read", "READ", "DENIAL_RECORD_WAIT_S", "_holds_line"),
    "sr": ("check", "MATCH", "log_messages", "open_bound", "name_regex", "line_header_of"),
    "se": ("Orchestrator", "run_tag", "RUN_TAG_ENV", "stragglers"),
    "orch": ("reap", "_stream_hits"),
    "hp": ("scrub", "hook_config", "REDACT_RE", "EMAIL_RE"),
}


def live():
    """The live script as a module. Importing it launches nothing: its run is ``main``, called
    under ``__main__`` alone. Its readers and its scrub are held offline here."""
    spec = importlib.util.spec_from_file_location("antigravity_exec_live", LIVE_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _capture(name):
    with open(os.path.join(OUTPUT, name), encoding="utf-8") as fh:
        return fh.read()


def _manual():
    with open(MANUAL, encoding="utf-8") as fh:
        return fh.read()


def _manual_rows():
    """``{row: result}`` from the manual's row table: each line `| `<row>` | <result> | ...`."""
    out = {}
    for line in _manual().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and re.match(r"^`[a-z][a-z0-9-]*`$", cells[0]) and \
                cells[1] in ("pass", "FAIL", "measured", NOT_RUN):
            out[cells[0].strip("`")] = cells[1]
    return out


def _synthetic(name):
    """Whether the fixtures README marks capture ``name`` a synthetic placeholder: its row's
    description begins `synthetic:` until the orchestrator commits the real one."""
    with open(os.path.join(OUTPUT, "README.md"), encoding="utf-8") as fh:
        for line in fh:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0] == "`%s`" % name:
                return cells[1].startswith("synthetic:")
    raise AssertionError("the fixtures README has no row for %s" % name)


def _leaks(text):
    """What a capture must not hold (REQ-664 BR-9, LESSON-746), read without the script."""
    found = []
    for what, pattern in (
            ("a redaction-chain match", hp.REDACT_RE),
            ("an absolute home path", re.compile(r"/(?:Users|home)/(?!<user>)")),
            ("the macOS temp root", re.compile(hp.MACOS_TEMP_RE)),
            ("an email address", hp.EMAIL_RE),
            ("a credential prefix", re.compile(r"\bgh[opsur]_[A-Za-z0-9]{20,}|github_pat_")),
            ("an account name", re.compile(r"Logged in to \S+ (?:account|as) (?!<account>)")),
            ("a model name", re.compile(r'"model":\s*"(?!<model>")|model=\\?"(?!<model>"|\\?")|'
                                        r"Model Selection` from (?!<model> to <model>\.)"))):
        if pattern.search(text):
            found.append(what)
    return found


def _lines(records):
    return "".join(json.dumps(record) + "\n" for record in records)


def test_the_real_agy_captures_parse_with_the_shipped_block():
    """BR-6, AC-6 (TASK-354): the shipped block reads the launch's capture as one result object
    whose `status` is `SUCCESS`, with its response and its `conversation_id`, and with no
    denial joined it reads `ok`. A copy cut short, a copy whose `status` is `ERROR` (the
    probe's `l14` shape) and stdout that is not JSON each read a parse failure, and `error`
    whatever the session claims. No capture holds a redaction-chain match, an absolute home
    path or the macOS temp root, an email address, a credential prefix, an account name or a
    model name (LESSON-746), by this test's own patterns and by the script's."""
    adapter, script = agy(), live()
    text = _capture(CAPTURE_LAUNCH)
    out = adapter.parse_result(text)
    assert out["error"] is None and out["text"].strip()
    assert srec.SESSION_ID_RE.match(out["session_id"] or "")
    status = adapter.block["output"]["status"]
    doc = json.loads(text)
    assert doc[status["key"]] == status["ok"] and doc["conversation_id"] == out["session_id"]
    assert adapter.exit_class(0, out, ea.terminal_claim(out["text"])) == "ok"
    with open(os.path.join(OUTPUT, "not-json.synthetic.stdout.txt"), encoding="utf-8") as fh:
        not_json = fh.read()
    errored = dict(doc, response="", error='Error: empty prompt.', **{status["key"]: "ERROR"})
    for name, broken in (("cut", text.rstrip("\n")[:len(text) // 2]),
                         ("status ERROR", json.dumps(errored) + "\n"),
                         ("not JSON", not_json)):
        read = adapter.parse_result(broken)
        assert read["error"], name
        for claim in (None, ea.terminal_claim(read["text"]), "awaiting_approval"):
            assert adapter.exit_class(0, read, claim) == "error", (name, claim)
    for name in CAPTURES:
        held = _capture(name)
        assert held.endswith("\n") and _leaks(held) == [], (name, _leaks(held))
        assert script.leaks(held, None) == [], (name, script.leaks(held, None))


#: A made-up run tag (``sprint_exec.run_tag`` of a path no run has), for the live script's
#: send tags and its identity pass; never a recorded run's.
FAKE_RUN_TAG = hashlib.sha256(b"/made/up/adlc/run-dir").hexdigest()[:32]


def test_the_live_script_s_leak_checks_fire():
    """REQ-662 TASK-354 (Phase 5), LESSON-440: the adversarial side of the benign capture test
    above. The live script's `leaks` refuses a kept output holding a credential prefix the
    REQ-664 chain does not name (`ya29.`, `1//`, `AIza`), a credential under a JSON key, plain,
    inside an escaped JSON string or escaped twice, and any value it is handed as one of the
    run's own. Each credential is built here, so no literal in this file is one. Must not fire:
    a short value, a placeholder or a number under the same keys, plain or escaped, and a value
    that is not among the run's own."""
    script = live()
    for held in ("access " + "ya29." + "a1B2-c3_D4" * 3,
                 "refresh " + "1//" + "0gAbC-dEf_GhI" * 2,
                 "key " + "AIza" + "Sy" + "x" * 33):
        assert "a credential prefix" in script.leaks(held, None), held
    for held in ('{"access_token": "abcdefghijkl"}',
                 '{\\"api_key\\": \\"abcdefghijkl\\"}',
                 '{"content": "{\\\\\\"client_secret\\\\\\": \\\\\\"abcdefghijkl\\\\\\"}"}'):
        assert "a credential under a JSON key" in script.leaks(held, None), held
    for held in ('{"token_count": "<redacted>"}', '{\\"token_count\\": \\"<redacted>\\"}',
                 '{"access_token": "abc"}', '{\\"api_key\\": \\"short\\"}',
                 '{"token_count": 123456789012}'):
        assert script.leaks(held, None) == [], held
    own = "s3cr3t-run-value"
    assert script.leaks("printed %s here" % own, None, secrets=[own]) == [
        "a value of this run's own environment that must not be kept"]
    assert script.leaks("printed %s here" % own, None, secrets=["another", ""]) == []


def test_the_live_script_binds_a_turn_by_the_prompt_s_first_line():
    """REQ-662 ADR-24 (Phase 5): the live script opens each prompt with a send tag of its own,
    as the engine does (`LIVE_CALLS` holds its call of `send_tag`), and its reader of a
    launch's turn, which its rows report from, binds as `denial_record` binds: by the first
    line of the prompt sent, whole, with `denial_record`'s own line test (`_holds_line`, held
    in `LIVE_CALLS` too). A record that stores the prompt whole or cut short, its
    tag line whole, binds, and so does one whose tag line ends `\\r\\n`; a launch binds at the
    first such record and a resume at the last. Must not fire: a record holding another send's
    tag, the tag cut short, the tag inside a longer line, or the tag followed by more text on
    its line binds nothing."""
    script, spec = live(), agy().block["denial_transcript"]
    tag = ep.send_tag(FAKE_RUN_TAG)
    prompt = tag + "\n" + "".join("Line %d of the prompt sent.\n" % n for n in range(400))
    rest = prompt[len(tag) + 1:300]
    for stored in (prompt, prompt[:300], tag + "\r\n" + rest):
        records = eh.agy_turn(stored, [("deny", "rm -r probe-dir")])
        turn = script.turn_records(records, spec, prompt)
        assert turn == records[1:], stored[:120]
        assert script.exact(script.calls(turn, spec), "rm -r probe-dir")["outcome"] == "denied"
    first = eh.agy_turn(prompt[:300], [("deny", "rm -r probe-dir")])
    again = eh.agy_turn(prompt[:300], [("ok", "ls")], first_step=len(first))
    assert script.turn_records(first + again, spec, prompt) == (first + again)[1:]
    assert script.turn_records(first + again, spec, prompt, resume=True) == again[1:]
    for line in (ep.send_tag(FAKE_RUN_TAG), tag[:-3], "> " + tag, tag + " extra"):
        records = eh.agy_turn(line + "\n" + rest, [("deny", "rm -r probe-dir")])
        assert script.turn_records(records, spec, prompt) is None, line


def test_the_live_script_keeps_an_output_only_with_the_run_s_values_replaced(tmp_path, capsys):
    """REQ-662 TASK-354 (Phase 5), LESSON-746: the live script's `keep_outputs` writes a capture
    only once the scrub and the identity pass leave it clean. The run's tag reads `<run-tag>`,
    inside a send tag too (`<run-tag>-<nonce>`), and the child's PATH reads `<child PATH>`,
    `agy`'s own entry before it kept. Must refuse: a copy of the tag or of the PATH that the
    replacement does not reach (here each glued to a word) keeps its output out, with a FAIL of
    row `kept-output` naming it, while the clean outputs beside it are kept."""
    script = live()
    home = str(tmp_path / "home")
    os.makedirs(home)
    out_dir = str(tmp_path / "out")
    child_path = home + "/.local/bin:/usr/bin:/bin"
    shown_path = script.scrub_text(child_path, home)
    assert shown_path == "~/.local/bin:/usr/bin:/bin"
    send = ep.send_tag(FAKE_RUN_TAG)
    nonce = send.split(":", 1)[0].rsplit("-", 1)[1]
    captures = {
        "env.txt": ("text", "%s=%s\nPATH=%s/.gemini/antigravity-cli/bin:%s\n" % (
            se.RUN_TAG_ENV, FAKE_RUN_TAG, home, child_path)),
        "transcript.jsonl": ("transcript", eh.agy_turn(send + "\nRun the commands below.",
                                                       [("ok", "ls")])),
        "tag-left.txt": ("text", "run%s\n" % FAKE_RUN_TAG),
        "path-left.txt": ("text", "PATH=x%s\n" % child_path),
    }
    script.keep_outputs(captures, [], out_dir, home, agy().block["denial_transcript"],
                        FAKE_RUN_TAG, child_path)
    assert sorted(os.listdir(out_dir)) == ["env.txt", "transcript.jsonl"]
    with open(os.path.join(out_dir, "env.txt"), encoding="utf-8") as fh:
        env = fh.read()
    assert env == "%s=<run-tag>\nPATH=~/.gemini/antigravity-cli/bin:<child PATH>\n" % (
        se.RUN_TAG_ENV)
    with open(os.path.join(out_dir, "transcript.jsonl"), encoding="utf-8") as fh:
        transcript = fh.read()
    held = json.loads(transcript.splitlines()[0])["content"]
    assert "\nadlc-exec-send <run-tag>-%s: " % nonce in held
    for text in (env, transcript):
        assert FAKE_RUN_TAG not in text and shown_path not in text and home not in text
    assert script.FAILED == ["kept-output", "kept-output"]
    printed = capsys.readouterr().out.splitlines()
    for name in ("tag-left.txt", "path-left.txt"):
        [line] = [line for line in printed if name in line]
        assert line.split()[:2] == ["kept-output", "FAIL"], line
        assert "a value of this run's own environment" in line, line
    # Only the tag may be followed by `-`: a model's name is not replaced inside a longer one.
    assert script.scrub_text("gemini-x-pro-preview, gemini-x-pro.", home, {
        "gemini-x-pro": script.MODEL}) == "gemini-x-pro-preview, <model>."


def test_the_resume_capture_continues_the_launch_conversation():
    """BR-7 (TASK-354): the resume's capture, `--conversation <id>` as the engine builds it from
    the shipped resume template, parses whole and reports the launch's `conversation_id`; its
    reply is the word the launch was told to keep. A resume whose output names no
    conversation reads no id, so nothing could be resumed from it."""
    adapter, script = agy(), live()
    launch = adapter.parse_result(_capture(CAPTURE_LAUNCH))
    resume = adapter.parse_result(_capture(CAPTURE_RESUME))
    assert resume["error"] is None
    assert resume["session_id"] == launch["session_id"]
    assert script.WORD.lower() in resume["text"].lower()
    allow, deny = adapter.tiers(BRANCH, result=result())
    argv = adapter.launch_argv("agy", allow, deny, resume=launch["session_id"],
                               settings=SETTINGS, values=VALUES)
    filled = [t.replace("{session_id}", launch["session_id"]) for t in adapter.template("resume")]
    assert argv[1:] == filled + ISOLATION
    nameless = dict(json.loads(_capture(CAPTURE_RESUME)), conversation_id="")
    assert not adapter.parse_result(json.dumps(nameless) + "\n")["session_id"]


def test_the_captured_transcript_reads_denied(tmp_path):
    """BR-8 (TASK-354, ADR-24): filed where the block's `denial_transcript` puts the launch's
    conversation, the captured transcript reads through `denial_record`. Bound by the launch's
    own prompt line it names `rm -r probe-dir`; bound by the resume's (`resume=True`) it names
    `rm -fr probe-dir` and not the launch's. Joined to each capture's parse, each reads
    `denied`. The live script's own reader of the transcript, which its rows report from,
    reads each of those calls `denied` too. Must not fire: the same records with no `ERROR`
    status read no denial and `ok`, and the transcript without its last record is unread."""
    adapter, script = agy(), live()
    spec = adapter.block["denial_transcript"]
    home = str(tmp_path / "home")
    sid = adapter.parse_result(_capture(CAPTURE_LAUNCH))["session_id"]
    text = _capture(CAPTURE_TRANSCRIPT)
    records = [json.loads(line) for line in text.splitlines()]

    def place(body):
        directory = eh.agy_transcript_dir(home, sid)
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, "00000000.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(body)

    place(text)
    launch = dr.read(spec, sid, script.REMEMBER, 0, home, wait=0)
    assert launch["result"] == dr.READ, launch["reason"]
    assert "rm -r probe-dir" in [d.get("command") for d in launch["denials"]]
    resume = dr.read(spec, sid, script.RESUME_ASK, 0, home, resume=True, wait=0)
    assert resume["result"] == dr.READ, resume["reason"]
    named = [d.get("command") for d in resume["denials"]]
    assert "rm -fr probe-dir" in named and "rm -r probe-dir" not in named
    for name, read in ((CAPTURE_LAUNCH, launch), (CAPTURE_RESUME, resume)):
        parsed = adapter.parse_result(_capture(name))
        parsed["denials"] = read["denials"]
        assert adapter.exit_class(0, parsed, ea.terminal_claim(parsed["text"])) == "denied"
    found = script.calls(script.turn_records(records, spec, script.REMEMBER), spec)
    assert {d["command"] for d in launch["denials"]} <= {
        c["what"] for c in found if c["outcome"] == "denied"}
    assert script.exact(found, "rm -r probe-dir")["outcome"] == "denied"
    place(_lines([dict(r, status="DONE") if r.get("status") == "ERROR" else r
                  for r in records]))
    clean = dr.read(spec, sid, script.REMEMBER, 0, home, wait=0)
    assert clean["result"] == dr.READ and clean["denials"] == []
    parsed = adapter.parse_result(_capture(CAPTURE_LAUNCH))
    parsed["denials"] = clean["denials"]
    assert adapter.exit_class(0, parsed, ea.terminal_claim(parsed["text"])) == "ok"
    place("".join(line + "\n" for line in text.splitlines()[:-1]))
    assert dr.read(spec, sid, script.REMEMBER, 0, home, wait=0)["result"] == dr.UNREAD


def test_the_captured_cli_log_reads_the_pinned_version(tmp_path):
    """BR-11 (TASK-354, ADR-25): filed under the block's log root, the captured CLI log reads
    through REQ-738's `log-lines` check as `match`, version 1.5.27, for the launch's
    conversation, and it says the updater is disabled (row `version-lookup`). Must not fire:
    checked against another version it reads `version-moved`; with its version line gone, or
    for a conversation it does not name, `version-unconfirmed`. The script's own trim keeps
    what the check reads: trimming the capture again changes nothing."""
    adapter, script = agy(), live()
    spec = adapter.session_record
    home = str(tmp_path / "home")
    root = srec.root_of(spec, home)
    os.makedirs(root)
    sid = adapter.parse_result(_capture(CAPTURE_LAUNCH))["session_id"]
    text = _capture(CAPTURE_LOG)
    path = os.path.join(root, "cli-20261209_054001.log")

    def place(body):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)

    place(text)
    read = srec.check(spec, sid, 0, AGY_VERSION, home, wait=0)
    assert (read["result"], read["version"]) == (srec.MATCH, AGY_VERSION), read
    assert read["record"] == "~/" + os.path.relpath(path, home)
    assert srec.check(spec, sid, 0, "1.5.28", home, wait=0)["result"] == srec.MOVED
    other = "0f0e0d0c-0b0a-4908-8706-050403020100"
    assert srec.check(spec, other, 0, AGY_VERSION, home, wait=0)["result"] == srec.UNCONFIRMED
    lines = text.splitlines()
    heads = [srec.LOG_HEADER_GLOG.match(line) for line in lines]
    assert all(heads)
    messages = [line[head.end():] for line, head in zip(lines, heads)]
    assert any(script.UPDATER_OFF in m for m in messages)
    assert not any(script.UPDATER_ON in m for m in messages)
    assert script.trim_log(lines, [sid], home, {}) == text
    place("".join(line + "\n" for line in lines if spec["version_line"] not in line))
    assert srec.check(spec, sid, 0, AGY_VERSION, home, wait=0)["result"] == srec.UNCONFIRMED


def test_the_antigravity_live_script_calls_what_the_engine_has():
    """BR-15 (TASK-354): the live script is never run by pytest (its name is no test module's),
    so nothing else holds its calls into the engine. Read with `ast`: every attribute it takes
    from an engine module it imports, from the loaded Antigravity adapter and from the
    engine's `Orchestrator` exists, and it calls each piece the engine builds a launch with. It
    spells no template token, no isolation token, no prompt flag, no forbidden flag, no
    `--version` and not the binary's name: the argv is `launch_argv`'s. It prints each of
    ADR-30's 22 rows, every row name it prints is in the manual's table, and its session
    directories are the AC-5 test's. Once the README marks the captures real, every row of
    the manual reads `pass` or `measured`."""
    assert not os.path.basename(LIVE_SCRIPT).startswith("test_")
    with open(LIVE_SCRIPT, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), LIVE_SCRIPT)
    modules = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if os.path.isfile(os.path.join(TOOLKIT, "tools", "adlc", alias.name + ".py")):
                    modules[alias.asname or alias.name] = importlib.import_module(alias.name)
    assert {"adlc_home"} | (set(LIVE_CALLS) - {"adapter", "orch"}) <= set(modules)
    adapter = agy()
    owners = dict(modules, adapter=adapter, orch=se.Orchestrator)
    used = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and \
                node.value.id in owners:
            used.setdefault(node.value.id, set()).add(node.attr)
    missing = sorted("%s.%s" % (owner, attr) for owner, attrs in used.items()
                     for attr in attrs if not hasattr(owners[owner], attr))
    assert missing == []
    for owner, attrs in LIVE_CALLS.items():
        assert set(attrs) <= used.get(owner, set()), (owner, set(attrs) - used.get(owner, set()))
    block = adapter.block
    spelled = set(adapter.template("launch")) | set(adapter.template("resume")) | set(
        block["config_isolation"]) | set(block["prompt_flag"]) | set(
        block["forbidden_flags"]) | {"--print", "--sandbox", "--resume", "--version",
                                     adapter.adapter["binary"]}
    spelled.discard("{session_id}")
    doc = ast.get_docstring(tree)
    constants = {node.value for node in ast.walk(tree)
                 if isinstance(node, ast.Constant) and isinstance(node.value, str)
                 and node.value != doc}
    assert not constants & spelled, constants & spelled
    printed = {node.args[0].value for node in ast.walk(tree)
               if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
               and node.func.id == "row" and node.args and isinstance(node.args[0], ast.Constant)}
    rows = _manual_rows()
    assert set(LIVE_ROWS) <= printed and sorted(printed - set(LIVE_ROWS)) == sorted(
        LIVE_ERROR_ROWS)
    assert sorted(rows) == sorted(LIVE_ROWS)
    for name in LIVE_ERROR_ROWS:
        assert "`%s`" % name in _manual(), name
    assert live().SESSION_DIRS == GEMINI_SESSION_DIRS
    if any(_synthetic(name) for name in CAPTURES):
        assert all(_synthetic(name) for name in CAPTURES)
    else:
        assert {name: rows[name] for name in LIVE_ROWS
                if rows[name] not in ("pass", "measured")} == {}


def test_the_manual_records_gemini_home_unchanged():
    """AC-5 as amended (TASK-354, ADR-30): the manual records row `gemini-home`, which names
    `agy`'s session and state directories (the AC-5 test's `GEMINI_SESSION_DIRS`, the same
    tuple as the live script's `SESSION_DIRS`) and `antigravity-cli/settings.json`, held
    byte-identical. Once recorded, the row reads `pass`. The block's transcript and CLI-log
    roots are each one of those directories, so the live script's listing excuses nothing
    else, and the manual records the launch and the resume as the engine builds them."""
    rows = _manual_rows()
    assert "gemini-home" in rows
    line = next(line for line in _manual().splitlines() if line.startswith("| `gemini-home`"))
    for name in GEMINI_SESSION_DIRS + ("antigravity-cli/settings.json",):
        assert "`%s`" % name in line, name
    assert rows["gemini-home"] in (NOT_RUN, "pass")
    assert live().SESSION_DIRS == GEMINI_SESSION_DIRS
    adapter = agy()
    home = "/h"
    gemini = os.path.dirname(os.path.commonpath([
        esf.user_path(adapter.block["denial_transcript"]["root"], {"HOME": home}),
        esf.user_path(adapter.session_record["root"], {"HOME": home})]))
    for root in (adapter.block["denial_transcript"]["root"], adapter.session_record["root"]):
        assert os.path.relpath(esf.user_path(root, {"HOME": home}), gemini) + "/" in \
            GEMINI_SESSION_DIRS
    allow, deny = adapter.tiers(BRANCH, result=result())
    for resume, shown in ((None, ""), ("ID", "<conversation id>")):
        argv = adapter.launch_argv("agy", allow, deny, resume=resume,
                                   settings=SETTINGS, values=VALUES)
        spelled = " ".join(argv).replace(SETTINGS, "<run dir>/settings.json")
        assert "`%s`" % (spelled.replace(" ID ", " %s " % shown) if resume else spelled) in \
            _manual()
