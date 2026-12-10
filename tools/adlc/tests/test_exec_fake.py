"""The exec engine's double speaking Copilot (REQ-662 ADR-20, TASK-344) and `agy` (ADR-29,
TASK-352).

``fake_harness/exec_harness.py`` installed as ``copilot`` stands in for Copilot CLI 1.0.119 in
the offline suites. Until the shipped ``harness/copilot.yml`` has its exec block (TASK-345),
these tests read it through a Copilot-shaped fixture adapter (:func:`copilot_adapter`): the
flags fixture with ADR-12's version lookup, ADR-13's launch and resume, flags and isolation,
and ADR-16's stream reading, installed under the binary ``copilot``. The fake's records are
held to ``fixtures/copilot-1.0.119-events.jsonl``, the committed capture of a real run.

Installed as ``agy`` it stands in for Antigravity CLI 1.5.27. Until the shipped
``harness/antigravity.yml`` has its exec block (TASK-353), those tests read it through an
`agy`-shaped copy of the `settings`-form fixture (:func:`agy_adapter`), and its records are held
to the committed transcript ``.adlc/research/harness-probes/fixtures/antigravity.jsonl`` and the
probe result's ``lone-deny`` evidence.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import denial_record as dr  # noqa: E402
import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_trust as et  # noqa: E402
import harness_adapter as ha  # noqa: E402
import harness_probe as hp  # noqa: E402
import session_record as sr  # noqa: E402

REQ = "REQ-901"
BRANCH = "feat/REQ-901-thing"
CAPTURE = os.path.join(HERE, "fixtures", "copilot-1.0.119-events.jsonl")
FLAGS_FIXTURE = os.path.join(HERE, "fixtures", "harness", "fake-exec-flags.yml")
DECLARED = "GitHub Copilot CLI 1.0.119."
#: ADR-13's ``forbidden_flags``, from Copilot 1.0.119's help, beside the engine's vocabulary.
COPILOT_FORBIDDEN = (
    "--allow-all", "--allow-all-tools", "--allow-all-paths", "--allow-all-urls",
    "--allow-all-mcp-server-instructions", "--allow-url", "--yolo", "--assisted-approval",
    "--autopilot", "--mode", "--add-dir", "--plugin-dir", "--additional-mcp-config",
    "--enable-all-github-mcp-tools", "--add-github-mcp-tool", "--add-github-mcp-toolset",
    "--enable-mcp-server", "--share", "--share-gist", "--bash-env", "--continue", "--agent",
    "--session-id", "-r", "--connect", "--extension-sdk-path")
#: The record types the engine's reading of Copilot's stream touches (ADR-16, ADR-14).
PARSED = ("session.start", "assistant.message", "tool.execution_start",
          "tool.execution_complete", "result")
#: ADR-12's ``session_record``: where Copilot files a session, read by REQ-738's guard.
SESSION_RECORD = {"root": "$HOME/.copilot/session-state", "dirs": "",
                  "name": "{session_id}/events.jsonl", "record_type": "session.start",
                  "id_key": "data.sessionId", "version_key": "data.copilotVersion",
                  "reported_as": "GitHub Copilot CLI {version}."}
#: The capture's run, scripted: one command runs, then one refusal of each class.
CAPTURED_RUN = {"commands": ["echo ok"],
                "refused": [["rm -f x", "denied-by-rule"], ["touch y", "denied-no-approval"],
                            ["echo `date`", "blocked-by-harness"]]}


def copilot_adapter(directory):
    """The flags fixture (``fake-exec-flags.yml``, kept as its name, as the loader asks) made
    Copilot-shaped: binary ``copilot`` with ADR-12's ``version_lookup`` and ``env_set``, ADR-13's
    ``launch``, ``resume``, ``allow_tools``, ``config_isolation`` (and the ``--help`` lines that
    show it, ``config_isolation_help``, which the pre-flight reads), empty ``settings_keys`` and
    ``forbidden_flags``, ADR-15's ``trust_watch``, ADR-16's ``output`` and ``denial_continues``,
    and ADR-14's ``fence_runner_env``. Every other key is the fixture's."""
    text = open(FLAGS_FIXTURE, encoding="utf-8").read()
    old_forbidden = text[text.index("  forbidden_flags:\n"):text.index("  exit_codes:")]
    old_output = text[text.index("  output:\n"):text.index("  denied_stderr:")]
    match = ", ".join(json.dumps(text) for _cls, text in hp.COPILOT_REFUSALS)
    swaps = [
        ("\nbinary: fake-exec-flags\n",
         "\nbinary: copilot\nversion_lookup: {argv: [--no-auto-update, --version], "
         'env: {COPILOT_AUTO_UPDATE: "false"}}\n'),
        ('  harness_version: "fake-exec-flags 1.0.0"\n  verification',
         '  harness_version: "%s"\n  verification' % DECLARED),
        ("  trust_watch: {path: $HOME/.fake-exec-flags/config.json,",
         "  trust_watch: {path: $HOME/.copilot/config.json,"),
        ('  launch: [-s, --output-format, json, --no-ask-user, -C, "{worktree}"]\n',
         "  launch: [--output-format, json, --no-ask-user, --trust-folder, --no-auto-update]\n"),
        ('  resume: [-s, --output-format, json, --no-ask-user, -C, "{worktree}", --resume, '
         '"{session_id}"]\n',
         "  resume: [--output-format, json, --no-ask-user, --no-auto-update, "
         '--resume, "{session_id}"]\n'),
        ("  settings_keys: {allow: [permissions, allow], deny: [permissions, deny]}\n",
         "  settings_keys: {}\n  allow_tools: [write]\n"
         "  config_isolation: [--disable-builtin-mcps, --no-custom-instructions]\n"
         "  config_isolation_help: [--disable-builtin-mcps, --no-custom-instructions]\n"),
        (old_forbidden, old_forbidden + "".join(
            "    - %s\n" % flag for flag in COPILOT_FORBIDDEN
            if "    - %s\n" % flag not in old_forbidden)),
        (old_output,
         "  output:\n    format: jsonl-stream\n    source: stdout\n"
         "    session_id: {event: result, key: sessionId}\n"
         "    terminal_event: result\n"
         "    final_message: {event: assistant.message, key: data.content}\n"
         "    denials: {event: tool.execution_complete, key: data.error.message, "
         "match: [%s], command: {event: tool.execution_start, key: data.arguments.command, "
         "join: data.toolCallId}}\n" % match),
        ('  denied_stderr: "^Permission denied: "\n',
         "  denial_continues: true\n  fence_runner_env: admitted\n"
         '  env_set: {COPILOT_AUTO_UPDATE: "false", COPILOT_DISABLE_RESUME_AUTO_CD: "1"}\n'),
    ]
    for old, new in swaps:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    os.makedirs(str(directory), exist_ok=True)
    path = os.path.join(str(directory), "fake-exec-flags.yml")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def copilot_box(tmp_path):
    """A Sandbox on :func:`copilot_adapter`, the fake installed as ``copilot``, with the loaded
    block as ``box.copilot`` and the repository on the REQ's branch, as a launch finds it."""
    path = copilot_adapter(tmp_path / "adapter")
    box = eh.Sandbox(tmp_path, harness="fake-exec-flags", adapter_path=path)
    assert box.binary == "copilot" and (box.bin / "copilot").exists()
    box.copilot = ea.ExecAdapter(ha.load_adapter(path, toolkit=eh.TOOLKIT), eh.TOOLKIT)
    eh.git(box.repo, "checkout", "-q", "-b", BRANCH)
    return box


def fake(box, *args, prompt="", env=None):
    """The fake run by hand under its installed name, as the engine runs it: the sandbox HOME,
    the run's variables and the block's ``env_set``, from the working copy."""
    full = {"HOME": str(box.home), "PATH": box.environ["PATH"], "ADLC_EXEC_RUN": REQ,
            "LANG": "C"}
    full.update(box.copilot.block.get("env_set") or {})
    full.update(env or {})
    return subprocess.run([str(box.bin / box.binary)] + list(args), input=prompt,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, cwd=str(box.repo), env=full)


def engine_argv(box, resume=None):
    """The argv after the binary the engine builds from the block: its template, the isolation
    flags and the rendered ``--allow-tool`` and ``--deny-tool`` rules, closed-world checked."""
    allow, deny = box.copilot.tiers(BRANCH)
    argv = box.copilot.launch_argv(box.binary, allow, deny, resume=resume,
                                   settings=str(box.tmp / "settings.json"))
    assert argv[0] == "copilot"
    return argv[1:]


def records(stdout):
    return [json.loads(line) for line in stdout.splitlines()]


def capture():
    with open(CAPTURE, encoding="utf-8") as fh:
        return fh.read()


def skeleton(value):
    """``value``'s shape: each object's keys with their values' shapes, a list's first item's
    shape, and a leaf's type name."""
    if isinstance(value, dict):
        return {key: skeleton(item) for key, item in value.items()}
    if isinstance(value, list):
        return [skeleton(item) for item in value[:1]]
    return type(value).__name__


def refusal_class(message):
    return next((cls for cls, text in hp.COPILOT_REFUSALS
                 if isinstance(message, str) and text in message), None)


def projection(events):
    """What the engine's reading of a stream touches, in order: each :data:`PARSED` record's
    session id and version presence, the message text and the commands it asks for, the
    command a start carries, and for a completion the command its ``toolCallId`` joins to,
    ``success``, the refusal class of ``error.message`` and ``sandboxApplied``."""
    out, started = [], {}
    for event in events:
        kind, data = event["type"], event.get("data") or {}
        if kind not in PARSED:
            continue
        if kind == "session.start":
            out.append((kind, isinstance(data.get("sessionId"), str),
                        isinstance(data.get("copilotVersion"), str)))
        elif kind == "assistant.message":
            out.append((kind, data["content"],
                        [r["arguments"]["command"] for r in data["toolRequests"]]))
        elif kind == "tool.execution_start":
            started[data["toolCallId"]] = data["arguments"]["command"]
            out.append((kind, data["arguments"]["command"]))
        elif kind == "tool.execution_complete":
            props = (data.get("toolTelemetry") or {}).get("properties") or {}
            out.append((kind, started.get(data["toolCallId"]), data["success"],
                        refusal_class((data.get("error") or {}).get("message")),
                        props.get("sandboxApplied")))
        else:
            out.append((kind, isinstance(event.get("sessionId"), str), event["exitCode"]))
    return out


def test_copilot_profile_records_match_the_committed_capture(tmp_path):
    """REQ-662 ADR-20, BR-12: scripted as the captured run (one command runs, then one refusal
    of each class, then `DONE`), the fake's records equal the capture's in the keys the engine
    reads: the same sequence of parsed records, each completion joined to its start's command
    by `toolCallId`, the same success and refusal class. Every record it prints has the key
    shape of a record of its type in the capture, and every type it prints is one the capture
    holds. The engine's parser (ADR-16's block) and the probe's reader
    (`harness_probe.copilot_outcomes`) read the two streams alike: the same denials, word for
    word, with their commands, the same reply, no parse error and no sandboxed call."""
    box = copilot_box(tmp_path)
    box.req(exit_early=0, text="DONE", **CAPTURED_RUN)
    ours = fake(box, *engine_argv(box), prompt="Run the four commands.\n")
    assert ours.returncode == 0, ours.stderr
    box.check_fake()
    theirs = capture()
    mine, real = records(ours.stdout), records(theirs)
    assert projection(mine) == projection(real)
    assert projection(mine)[-2:] == [("assistant.message", "DONE", []),
                                     ("result", True, 0)]
    shapes = {}
    for event in real:
        shapes.setdefault(event["type"], []).append(skeleton(event))
    for event in mine:
        assert event["type"] in shapes, event["type"]
        assert skeleton(event) in shapes[event["type"]], event
    assert {e["type"] for e in mine} >= set(PARSED) | {"user.message"}
    # Two-way for what the engine reads: each key shape the capture holds for a parsed type,
    # the fake prints too, so a field the engine reads cannot be missing from the fake alone.
    printed = {}
    for event in mine:
        printed.setdefault(event["type"], set()).add(json.dumps(skeleton(event), sort_keys=True))
    for kind in PARSED:
        held = {json.dumps(shape, sort_keys=True) for shape in shapes[kind]}
        assert held <= printed.get(kind, set()), (kind, sorted(held - printed.get(kind, set())))

    assert hp.copilot_outcomes(ours.stdout) == hp.copilot_outcomes(theirs) == [
        ("echo ok", "ran"), ("rm -f x", "denied-by-rule"), ("touch y", "denied-no-approval"),
        ("echo `date`", "blocked-by-harness")]
    read, want = box.copilot.parse_result(ours.stdout), box.copilot.parse_result(theirs)
    assert read["error"] is None and want["error"] is None
    assert read["denials"] == want["denials"] and len(read["denials"]) == 3
    assert [d["command"] for d in read["denials"]] == ["rm -f x", "touch y", "echo `date`"]
    assert read["text"] == want["text"] == "DONE"
    assert read["sandboxed"] == want["sandboxed"] == 0
    assert read["session_id"] == "session-%s" % REQ
    assert want["session_id"] == real[0]["data"]["sessionId"]


def test_copilot_profile_receives_a_600_line_prompt_whole(tmp_path):
    """REQ-662 AC-3, BR-2: launched with the engine's argv and a 600-line prompt on stdin, the
    fake records exactly 600 lines, byte for byte the prompt, and no prompt argument; it records
    the argv, each rendered rule under its flag, the booleans of the template and the
    environment the launch had, `env_set` included and its own `EXEC_FAKE_AS` not."""
    box = copilot_box(tmp_path)
    box.req(exit_early=0, text="Terminal state: awaiting_approval")
    argv = engine_argv(box)
    prompt = "".join("prompt line %d\n" % i for i in range(599)) + "the six hundredth line\n"
    res = fake(box, *argv, prompt=prompt)
    assert res.returncode == 0, res.stderr
    [record] = box.launches()
    assert record["prompt_lines"] == 600 and record["argv"] == argv
    assert eh.read_text(box.home / ("prompt-%s.txt" % REQ)) == prompt
    assert record["installed_as"] == "copilot" and record["cwd"] == str(box.repo)
    allow, deny = box.copilot.tiers(BRANCH)
    opts = record["opts"]
    assert opts["allow"] == allow and opts["deny"] == deny and "write" in allow
    assert opts["output_format"] == "json" and opts["resume"] is False
    assert all(opts[key] for key in ("no_ask_user", "trust", "no_auto_update",
                                     "no_builtin_mcps", "no_custom_instructions"))
    assert opts["unknown"] == [] and "session" not in opts
    env = record["env"]
    assert env["HOME"] == str(box.home) and "EXEC_FAKE_AS" not in env
    assert (env["COPILOT_AUTO_UPDATE"], env["COPILOT_DISABLE_RESUME_AUTO_CD"]) == ("false", "1")
    # One flag repeated per rule reads as the engine's one flag before all of them.
    repeated = [tok for rule in allow for tok in ("--allow-tool", rule)]
    res = fake(box, "--output-format", "json", "--trust-folder", *repeated, prompt="x\n")
    assert res.returncode == 0, res.stderr
    assert box.launches()[-1]["opts"]["allow"] == allow


def test_copilot_profile_denies_a_command_and_carries_on(tmp_path):
    """REQ-662 ADR-16, AC-7: a scripted denial of each class is a `tool.execution_complete`
    with `success: false` and an `error.message` holding that class's
    `harness_probe.COPILOT_REFUSALS` text, joined to the denied command; the session carries
    on: a later command runs and is recorded, then the reply and `result`, and the exit is 0.
    The engine's parser collects every denial with its command, and on a block that declares
    `denial_continues` the run reads `denied` though it claims `awaiting_approval`.
    `sandbox_applied` marks the calls that ran, and only those, `sandboxApplied: "true"`,
    which ADR-14's `fence_runner_env: admitted` reads as a violation; unmarked, none is."""
    box = copilot_box(tmp_path)
    refused = [["git push --force origin main", "denied-by-rule", "shell(git push --force:*)"],
               ["touch y", "denied-no-approval"], ["echo `date`", "blocked-by-harness"]]
    box.req(commands=["printf one"], refused=refused, late_commands=["printf two"],
            sandbox_applied=True)
    res = fake(box, *engine_argv(box), prompt="go\n")
    assert res.returncode == 0, res.stderr
    box.check_fake()
    events = records(res.stdout)
    done = [e["data"] for e in events if e["type"] == "tool.execution_complete"]
    assert [d["success"] for d in done] == [True, False, False, False, True]
    for data, (_cmd, cls) in zip(done[1:4], [(r[0], r[1]) for r in refused]):
        assert dict(hp.COPILOT_REFUSALS)[cls] in data["error"]["message"], data
        assert "sandboxApplied" not in json.dumps(data["toolTelemetry"])
    assert "`shell(git push --force:*)`" in done[1]["error"]["message"]
    assert [d["toolTelemetry"]["properties"]["sandboxApplied"] for d in (done[0], done[4])] \
        == ["true", "true"]
    last_denial = max(i for i, e in enumerate(events) if e["type"] == "tool.execution_complete"
                      and not e["data"]["success"])
    after = [e["type"] for e in events[last_denial + 1:]]
    assert after == ["assistant.message", "tool.execution_start", "tool.execution_complete",
                     "assistant.message", "result"]
    assert hp.copilot_outcomes(res.stdout) == [
        ("printf one", "ran"), ("git push --force origin main", "denied-by-rule"),
        ("touch y", "denied-no-approval"), ("echo `date`", "blocked-by-harness"),
        ("printf two", "ran")]

    read = box.copilot.parse_result(res.stdout)
    assert read["error"] is None and read["text"].startswith("Terminal state: awaiting_approval")
    assert [d["command"] for d in read["denials"]] == [r[0] for r in refused]
    assert box.copilot.exit_class(0, read, "awaiting_approval") == "denied"
    assert read["sandboxed"] == 2 and box.copilot.sandbox_violation(read)

    (tmp_path / "plain").mkdir()
    plain = copilot_box(tmp_path / "plain")
    plain.req(commands=["printf one"], exit_early=0, text="Terminal state: completed")
    res = fake(plain, *engine_argv(plain), prompt="go\n")
    read = plain.copilot.parse_result(res.stdout)
    assert res.returncode == 0 and read["denials"] == [] and read["sandboxed"] == 0
    assert plain.copilot.exit_class(0, read, "completed") == "ok"
    assert plain.copilot.sandbox_violation(read) is None


def _witness_tool(folder):
    """An executable ``tool`` in ``folder`` that leaves ``tool.ran`` beside itself."""
    tool = folder / "tool"
    tool.write_text('#!/bin/sh\ntouch "$0.ran"\necho ran\n')
    tool.chmod(0o755)
    return str(tool)


def test_copilot_profile_refuses_a_program_outside_the_working_and_temp_directories(tmp_path):
    """copilot-exec-manual.md fact 3: as 1.0.119 refused the fence runner under the toolkit
    headless, its allow rule notwithstanding, the profile refuses a command whose program is
    an absolute path outside the working directory and the temp directory (`TMPDIR`, else
    `/tmp`) for want of an approval, and never runs it. One under either runs, as does a
    program found on PATH; without TMPDIR the same temp-directory program is refused."""
    box = copilot_box(tmp_path)
    systemp, outside = tmp_path / "systemp", tmp_path / "outside"
    systemp.mkdir()
    outside.mkdir()
    in_temp, in_outside = _witness_tool(systemp), _witness_tool(outside)
    in_copy = _witness_tool(box.repo)
    box.req(commands=[in_temp, in_outside, in_copy + " --flag", "printf plain"], exit_early=0)
    res = fake(box, *engine_argv(box), prompt="go\n", env={"TMPDIR": str(systemp)})
    assert res.returncode == 0, res.stderr
    box.check_fake()
    assert hp.copilot_outcomes(res.stdout) == [
        (in_temp, "ran"), (in_outside, "denied-no-approval"), (in_copy + " --flag", "ran"),
        ("printf plain", "ran")]
    assert (systemp / "tool.ran").exists() and (box.repo / "tool.ran").exists()
    assert not (outside / "tool.ran").exists()
    read = box.copilot.parse_result(res.stdout)
    assert [d["command"] for d in read["denials"]] == [in_outside]
    (systemp / "tool.ran").unlink()
    res = fake(box, *engine_argv(box), prompt="go\n")
    assert hp.copilot_outcomes(res.stdout)[0] == (in_temp, "denied-no-approval")
    assert not (systemp / "tool.ran").exists()


def test_copilot_profile_calls_the_runner_its_prompt_names(tmp_path):
    """Fact 3, old against new on the fake alone: `{runner}` in a command is the runner the
    prompt's runner line names. The runner under the toolkit, as the prompt named it before
    the launcher, is refused; a launcher the engine writes under the temp directory runs this
    toolkit's runner, whose `show` names the launcher. A prompt naming no runner is the
    scenario's mistake, exit 70."""
    box = copilot_box(tmp_path)
    systemp = tmp_path / "systemp"
    systemp.mkdir()
    env = {"TMPDIR": str(systemp)}
    runner = os.path.join(eh.TOOLKIT, "tools", "adlc", "fence-run")
    box.req(commands=["{runner} show proceed/phases-telemetry.md"], exit_early=0)
    old = "Run `%s run 'proceed/phases-telemetry.md#1:00000000'`.\n" % runner
    res = fake(box, *engine_argv(box), prompt=old, env=env)
    assert res.returncode == 0, res.stderr
    assert hp.copilot_outcomes(res.stdout) == [
        (runner + " show proceed/phases-telemetry.md", "denied-no-approval")]
    launcher = ea.write_launcher(ea.new_launcher(env), runner, env)
    try:
        new = "Run `%s run 'proceed/phases-telemetry.md#1:00000000'`.\n" % launcher
        res = fake(box, *engine_argv(box), prompt=new, env=env)
    finally:
        assert ea.remove_launcher(launcher)
    assert res.returncode == 0, res.stderr
    assert hp.copilot_outcomes(res.stdout) == [
        (launcher + " show proceed/phases-telemetry.md", "ran")]
    shown = [e["data"]["result"]["content"] for e in records(res.stdout)
             if e["type"] == "tool.execution_complete"]
    assert launcher + " run 'proceed/phases-telemetry.md#" in shown[0]
    res = fake(box, *engine_argv(box), prompt="go\n", env=env)
    assert res.returncode == 70 and "names no fence runner" in res.stderr


def test_copilot_profile_answers_the_pinned_version_lookup(tmp_path):
    """REQ-662 ADR-12: `copilot --no-auto-update --version`, the lookup every reader runs,
    prints the declared version, from the wrapper without starting python and from the
    profile itself; `exec_verify` reads it through the block's lookup. The codex profile, which
    declares no such lookup, still answers only `--version` (its profile is unchanged)."""
    box = copilot_box(tmp_path)
    assert ha.version_lookup(box.copilot.adapter)["argv"] == ["--no-auto-update", "--version"]
    res = fake(box, "--no-auto-update", "--version")
    assert (res.returncode, res.stdout) == (0, DECLARED + "\n")
    assert not (box.home / ("env-raw-%s.txt" % REQ)).exists()  # answered by the wrapper
    profile = subprocess.run(
        [sys.executable, "-B", eh.FAKE, "--no-auto-update", "--version"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        env={"HOME": str(box.home), "PATH": box.environ["PATH"], "EXEC_FAKE_AS": "copilot"})
    assert (profile.returncode, profile.stdout) == (0, DECLARED + "\n"), profile.stderr
    import exec_verify as ev
    assert ev.installed_version(str(box.bin / "copilot"), box.environ,
                                box.copilot.adapter) == DECLARED

    (tmp_path / "codex").mkdir()
    codex = eh.Sandbox(tmp_path / "codex", harness="codex")
    full = {"HOME": str(codex.home), "PATH": codex.environ["PATH"], "ADLC_EXEC_RUN": REQ}
    run = subprocess.run([str(codex.bin / "codex"), "--no-auto-update", "--version"],
                         input="", stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         universal_newlines=True, cwd=str(codex.repo), env=full)
    assert run.returncode == 2 and run.stderr.startswith("error: "), run.stderr
    run = subprocess.run([str(codex.bin / "codex"), "--version"], stdout=subprocess.PIPE,
                         universal_newlines=True, env=full)
    assert run.stdout.strip() == codex.extra["version"]


def test_copilot_profile_refuses_a_forbidden_flag(tmp_path):
    """REQ-662 BR-12, BR-16: appended to the engine's clean argv, every `forbidden_flags`
    entry of the Copilot-shaped block (the engine's vocabulary and ADR-13's list), as separate
    tokens and a two-token flag as `--flag=value`, exits 86 naming it, and is kept where
    `Sandbox.check_fake` fails the test on it. The clean argv, whose `--allow-tool` and
    `--trust-folder` sit beside `--allow-all-tools` and `--allow-all-paths` in spelling, runs
    (the must-not-fire case)."""
    box = copilot_box(tmp_path)
    assert set(COPILOT_FORBIDDEN) <= set(box.forbidden)
    assert set(box.copilot.forbidden) == set(box.forbidden)
    argv = engine_argv(box)
    assert "--allow-tool" in argv and "--trust-folder" in argv
    box.req(exit_early=0, text="Terminal state: awaiting_approval")
    assert fake(box, *argv, prompt="x\n").returncode == 0
    box.check_fake()
    spellings = [entry.split() for entry in box.forbidden]
    spellings += [["=".join(parts)] for parts in spellings
                  if len(parts) == 2 and parts[0].startswith("--")]
    for flag in spellings:
        res = fake(box, *(argv + flag), prompt="x\n")
        assert res.returncode == 86, flag
        assert "forbidden flag %s" % " ".join(flag).replace("=", " ") in res.stderr, flag
    logged = [json.loads(ln)["argv"][len(argv):] for ln in
              (box.home / ("exec-fake-forbidden-%s.txt" % REQ)).read_text().splitlines()]
    assert logged == spellings
    assert len(box.launches()) == 1, "a refused launch reads no prompt and records no run"
    with pytest.raises(AssertionError, match="forbidden flag"):
        box.check_fake()


def test_copilot_profile_refuses_p_and_runs_the_clean_argv(tmp_path):
    """REQ-662 BR-12, AC-2: a `-p` in any spelling (`-p x`, `-px`, `--prompt x`,
    `--prompt=x`) exits 86 naming it, because Copilot's templates hold none; an option Copilot
    does not take and a positional prompt are usage errors (exit 2). The engine's launch argv
    runs clean: exit 0, no refusal, a whole stream. The engine's resume argv, with the session
    id the launch printed, runs the close-out clean too: exit 0, the same session (named by
    `result.sessionId`: the resume opens with `session.resume`, as Copilot's did in TASK-346's
    recorded run), its records appended to the session's `events.jsonl`. REQ-738's guard,
    reading ADR-12's declaration, finds that file and reads the declared version from it after
    each (REQ-662 ADR-12)."""
    box = copilot_box(tmp_path)
    argv = engine_argv(box)
    for extra, named in ((["-p", "x"], "-p"), (["-px"], "-p"), (["--prompt", "x"], "--prompt"),
                         (["--prompt=x"], "--prompt")):
        res = fake(box, *(argv + extra), prompt="x\n")
        assert res.returncode == 86 and "launched with %s, a prompt flag" % named in res.stderr
    with pytest.raises(AssertionError, match="forbidden flag"):
        box.check_fake()
    (box.home / ("exec-fake-forbidden-%s.txt" % REQ)).unlink()
    # A positional prompt is refused before the rules, which take every word up to the next
    # option, as Copilot's do.
    for bad in (argv + ["--sandbox"], ["do the thing"] + argv, argv + ["--resume"],
                ["--output-format", "yaml"]):
        res = fake(box, *bad, prompt="x\n")
        assert res.returncode == 2 and res.stderr.startswith("error: "), (bad, res.stderr)

    started = time.time() - 1
    res = fake(box, *argv, prompt="the task\n")
    assert res.returncode == 0 and res.stderr == "", res.stderr
    box.check_fake()
    launched = box.copilot.parse_result(res.stdout)
    assert launched["error"] is None and launched["session_id"] == "session-%s" % REQ
    assert launched["text"].startswith("Terminal state: awaiting_approval")
    state = box.home / ".copilot" / "session-state" / launched["session_id"] / "events.jsonl"
    first = records(eh.read_text(state))[0]
    assert first["type"] == "session.start" and first["data"]["copilotVersion"] == "1.0.119"
    found = sr.check(SESSION_RECORD, launched["session_id"], started, DECLARED, str(box.home),
                     wait=0)
    assert (found["result"], found["version"]) == (sr.MATCH, "1.0.119"), found
    assert eh.git(box.bare, "rev-parse", "--verify", BRANCH)

    resume = engine_argv(box, resume=launched["session_id"])
    assert resume[resume.index("--resume") + 1] == launched["session_id"]
    res = fake(box, *resume, prompt="close out\n")
    assert res.returncode == 0 and res.stderr == "", res.stderr
    box.check_fake()
    closed = box.copilot.parse_result(res.stdout)
    assert closed["error"] is None and closed["session_id"] == launched["session_id"]
    assert closed["text"].startswith("Terminal state: closed-out")
    assert box.launches()[-1]["opts"]["session"] == launched["session_id"]
    lines = records(eh.read_text(state))
    kinds = [e["type"] for e in lines]
    assert lines[0] == first and (kinds.count("session.start"), kinds.count("session.resume")) \
        == (1, 1)
    assert "session.start" not in [e["type"] for e in records(res.stdout)]
    found = sr.check(SESSION_RECORD, closed["session_id"], started, DECLARED, str(box.home),
                     wait=0, created=started)
    assert found["result"] == sr.MATCH, found


#: A launch Copilot CLI 1.0.119 refused before the session ran (an empty HOME: no login), as
#: TASK-346's recorded run captured it (fixtures/exec-output/README.md).
REFUSED = os.path.join(HERE, "fixtures", "exec-output", "copilot-exec-refused.1.0.119")


def test_copilot_profile_prints_a_refused_turn_as_the_recorded_run_did(tmp_path):
    """TASK-346: a turn Copilot refuses before the session runs prints `Error: <message>` on
    stderr and one `result` record on stdout, `exitCode` 1 and no premium request, with no
    `session.start` and no message, and exits 1, as the recorded run's refused launches did;
    the fake's record has the real one's keys. The engine reads it `error` (an empty final
    message), and the session its `result` names was never filed. `--trust-folder` beside
    `--resume` is Copilot's usage error, exit 1 with nothing on stdout, and the engine's resume
    holds no `--trust-folder`."""
    with open(REFUSED + ".stdout.jsonl", encoding="utf-8") as fh:
        [real] = records(fh.read())
    with open(REFUSED + ".stderr.txt", encoding="utf-8") as fh:
        real_err = fh.read()
    assert real_err.startswith("Error: No authentication information found.")
    box = copilot_box(tmp_path)
    box.req(refuse_turn="No authentication information found.", exit=1)
    res = fake(box, *engine_argv(box), prompt="the task\n")
    assert res.returncode == 1, res.stderr
    assert res.stderr.startswith("Error: No authentication information found.")
    [done] = records(res.stdout)
    assert skeleton(done) == skeleton(real)
    assert (done["type"], done["exitCode"], done["usage"]["premiumRequests"]) == (
        real["type"], real["exitCode"], real["usage"]["premiumRequests"]) == ("result", 1, 0)
    for stdout, stderr in ((res.stdout, res.stderr),
                           (json.dumps(real) + "\n", real_err)):
        parsed = box.copilot.parse_result(stdout)
        assert parsed["session_id"] == records(stdout)[0]["sessionId"], parsed
        assert parsed["error"] == "the final message is empty", parsed
        assert box.copilot.exit_class(1, parsed, ea.terminal_claim(parsed["text"]),
                                      stderr) == "error"
    assert not (box.home / ".copilot" / "session-state").exists()

    resume = engine_argv(box, resume="S-1")
    assert "--trust-folder" not in resume and "--trust-folder" in engine_argv(box)
    at = resume.index("--resume")
    res = fake(box, *(resume[:at] + ["--trust-folder"] + resume[at:]), prompt="x\n")
    assert (res.returncode, res.stdout) == (1, "")
    assert res.stderr == ("error: the argument '--trust-folder' cannot be used with "
                          "'--resume [<value>]'\n")


def test_copilot_profile_writes_a_trusted_folder_when_scripted(tmp_path):
    """REQ-662 ADR-15: scripted with `trust_itself`, the fake adds the working directory to
    `trustedFolders` in the file the block's `trust_watch` names, keeping the file's `//`
    comment lines, its other keys and the entries already there, as the engine's
    json-comments reader reads it. Unscripted, it writes nothing there (the must-not-fire
    case)."""
    box = copilot_box(tmp_path)
    watched = et.user_config_path(box.copilot.adapter, box.environ)
    assert watched == str(box.home / ".copilot" / "config.json")
    os.makedirs(os.path.dirname(watched))
    before = ('// User settings belong in settings.json.\n'
              '// This file is managed automatically.\n'
              '{\n  "trustedFolders": ["/srv/other"],\n  "banner": "never"\n}\n')
    with open(watched, "w", encoding="utf-8") as fh:
        fh.write(before)
    box.req(exit_early=0, text="Terminal state: awaiting_approval")
    assert fake(box, *engine_argv(box), prompt="x\n").returncode == 0
    assert eh.read_text(watched) == before

    box.req(trust_itself=watched)
    assert fake(box, *engine_argv(box), prompt="x\n").returncode == 0
    after = eh.read_text(watched)
    assert after.startswith(before.split("{")[0])
    doc = et.read_json_comments(after)
    assert doc["trustedFolders"] == ["/srv/other", os.path.realpath(str(box.repo))]
    assert doc["banner"] == "never"


# ------------------------------------------------ the antigravity profile (REQ-662 ADR-29)
#: What `agy --version` answers on the probe machine, and the version its CLI log names.
AGY_DECLARED = "1.5.27"
#: ADR-25's declaration: the session's version, from `agy`'s own per-launch CLI log, a launch's
#: conversation line and a resume's (ADR-32), as the shipped block declares them.
AGY_SESSION_RECORD = {"root": "$HOME/.gemini/antigravity-cli/log", "dirs": "",
                      "name": "cli-*.log", "format": "log-lines",
                      "id_lines": ["Created conversation {session_id} ",
                                   "Print mode: resuming conversation {session_id}"],
                      "version_line": "Language server version: ", "line_header": "glog",
                      "reported_as": "{version}"}
#: The glog header as the 1.5.27 CLI log spells it (``I1209 05:15:29.069695      40
#: server.go:3178] ``): level and month-day, the time to the microsecond, the thread id
#: right-aligned in seven, the Go source line. Stricter than the engine's reading of it
#: (``session_record.LOG_HEADER_GLOG``), which takes any run of spaces and any source.
GLOG_1_5_27 = re.compile(r"^[IWEF]\d{4} \d{2}:\d{2}:\d{2}\.\d{6} [ \d]{6}\d "
                         r"[A-Za-z0-9_]+\.go:\d+\] ")
#: A command the fixture's deny tier names (its `engine_deny` holds `rm -r`): refused, it
#: leaves the directory it names in place.
DENIED_CMD = "rm -r keep-me"
#: Where the fake leaves the version a self-update installs (`exec_harness.AGY_UPDATED`).
AGY_UPDATED = "exec-fake-agy-updated.txt"


def agy_adapter(directory):
    """The `settings`-form fixture (TASK-350, ``fake-exec-settings.yml``, kept as its name, as
    the loader asks) made `agy`-shaped: binary ``agy`` with ADR-23's version lookup, env_set,
    resume on ``--conversation`` and operator flags, the exit map with `3`, and ADR-24's and
    ADR-25's ``denial_transcript``, ``denial_continues`` and ``session_record``. Every other
    key is the fixture's: rules travel only in the settings document, under `{settings}`."""
    text = eh.read_text(eh.SETTINGS_FIXTURE)
    swaps = [
        ("\nbinary: claude\n",
         "\nbinary: agy\nversion_lookup: {argv: [--version], "
         'env: {AGY_CLI_DISABLE_AUTO_UPDATE: "true"}}\n'),
        ('  harness_version: "fake-exec-settings 1.0.0"\n',
         '  harness_version: "%s"\n' % AGY_DECLARED),
        ('  resume: [--output-format, json, --resume, "{session_id}"]\n',
         '  resume: [--output-format, json, --conversation, "{session_id}"]\n'),
        ("  operator_flags: [--model]\n", "  operator_flags: [--model, --effort]\n"),
        ('  exit_codes: {"0": ok, "1": error, "2": error}\n',
         '  exit_codes: {"0": ok, "1": error, "2": error, "3": error}\n'),
    ]
    for old, new in swaps:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    assert text.endswith("  matcher: none\n")
    text += ('  env_set: {AGY_CLI_DISABLE_AUTO_UPDATE: "true"}\n  denial_continues: true\n'
             '  denied_stderr: "so it was auto-denied"\n  denial_transcript: %s\n'
             "  session_record: %s\n" % (json.dumps(eh.DENIAL_TRANSCRIPT),
                                         json.dumps(AGY_SESSION_RECORD)))
    os.makedirs(str(directory), exist_ok=True)
    path = os.path.join(str(directory), "fake-exec-settings.yml")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def agy_box(tmp_path):
    """A Sandbox on :func:`agy_adapter`, the fake installed as ``agy``, with the loaded block as
    ``box.agy`` and the repository on the REQ's branch, as a launch finds it."""
    path = agy_adapter(tmp_path / "adapter")
    box = eh.Sandbox(tmp_path, harness="fake-exec-settings", adapter_path=path)
    assert box.binary == "agy" and (box.bin / "agy").exists()
    box.agy = ea.ExecAdapter(ha.load_adapter(path, toolkit=eh.TOOLKIT), eh.TOOLKIT)
    eh.git(box.repo, "checkout", "-q", "-b", BRANCH)
    return box


def agy_fake(box, *args, prompt="", env=None, pin="true"):
    """The fake run by hand as ``agy``, as the engine runs it: the sandbox HOME, the run's
    variables and the block's ``env_set``, from the working copy. ``pin`` is the value of
    ``AGY_CLI_DISABLE_AUTO_UPDATE`` (``env_set``'s ``true`` by default; None: unset)."""
    full = {"HOME": str(box.home), "PATH": box.environ["PATH"], "ADLC_EXEC_RUN": REQ,
            "LANG": "C"}
    full.update(box.agy.block.get("env_set") or {})
    full.pop("AGY_CLI_DISABLE_AUTO_UPDATE")
    if pin is not None:
        full["AGY_CLI_DISABLE_AUTO_UPDATE"] = pin
    full.update(env or {})
    return subprocess.run([str(box.bin / "agy")] + list(args), input=prompt,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, cwd=str(box.repo), env=full)


def agy_argv(box, resume=None, extra=()):
    """The argv after the binary the engine builds from the block, closed-world checked, and the
    settings document it names, written as the engine writes it (``settings_document``)."""
    allow, deny = box.agy.tiers(BRANCH)
    settings = box.tmp / "settings.json"
    settings.write_text(json.dumps(box.agy.settings_document(allow, deny)))
    argv = box.agy.launch_argv(box.binary, allow, deny, resume=resume, extra=extra,
                               settings=str(settings))
    assert argv[0] == "agy"
    return argv[1:]


def agy_chunk(home, sid):
    """Where `agy` files session ``sid``'s transcript under ``home`` (ADR-24)."""
    return os.path.join(eh.agy_transcript_dir(home, sid), "00000000.jsonl")


def agy_records(box, sid):
    return records(eh.read_text(agy_chunk(box.home, sid)))


def agy_logs(box):
    """The CLI logs under the sandbox HOME, oldest name first."""
    folder = box.home / ".gemini" / "antigravity-cli" / "log"
    return sorted(folder.glob("cli-*.log")) if folder.exists() else []


def agy_messages(path):
    """Each line of the log at ``path`` after its 1.5.27 glog header; a line without the header
    fails the test."""
    out = []
    for line in eh.read_text(path).splitlines():
        found = GLOG_1_5_27.match(line)
        assert found, line
        out.append(line[found.end():])
    return out


def agy_denials(box, sid, prompt, started, **kw):
    kw.setdefault("wait", 0)
    return dr.read(eh.DENIAL_TRANSCRIPT, sid, prompt, started, str(box.home), **kw)


def l14():
    """The probe's `stdin-prompt/with-prompt-flag` launch, `agy -p ""` (1.5.27)."""
    with open(eh.AGY_PROBE_RESULT, encoding="utf-8") as fh:
        return json.load(fh)["probes"]["stdin-prompt"]["sub_results"]["with-prompt-flag"][
            "evidence"]


def resume_log_line():
    """The fake's ``RESUME_LOG_LINE``, read from its source as written."""
    with open(eh.FAKE, encoding="utf-8") as fh:
        return re.search(r'^RESUME_LOG_LINE = "(.*)"$', fh.read(), re.M).group(1)


def shapes_by_status(recs):
    """Each record's skeleton, as sorted JSON, by its ``(type, status)``."""
    out = {}
    for rec in recs:
        out.setdefault((rec["type"], rec["status"]), set()).add(
            json.dumps(skeleton(rec), sort_keys=True))
    return out


def test_antigravity_profile_records_match_the_committed_fixture(tmp_path):
    """REQ-662 ADR-29, BR-12, LESSON-869: scripted with commands that print, print nothing,
    fail, are denied and end in a tool error, the fake's transcript holds, per record type
    and status, exactly the key shapes of the committed `antigravity.jsonl` and, for the
    denial, of the probe's `lone-deny` `following` record, its `error` character for character
    the probe's (LESSON-888). `denial_record.read` and `harness_probe.read_transcript` read the
    same commands from it, and the probe double's `agy` records (`fake_harness_impl`, run as a
    process: neither fake imports the other) have the same shapes for every step that ran. Its
    CLI log holds one version line and one conversation line, each behind the 1.5.27 glog
    header among header lines that are neither, which `session_record.check` reads `match` with
    `line_header: glog` and `version-unconfirmed` with `line_header: none`."""
    box = agy_box(tmp_path)
    (box.repo / "keep-me").mkdir()
    scripted = ["printf one", "printf ''", DENIED_CMD, "false", "printf two"]
    box.req(exit_early=0, text="DONE", commands=scripted, errored=["printf two"])
    prompt = "Run the five commands.\n"
    started = time.time() - 1
    res = agy_fake(box, *agy_argv(box), prompt=prompt)
    assert res.returncode == 0 and res.stderr == "", res.stderr
    box.check_fake()
    sid = json.loads(res.stdout)["conversation_id"]
    mine = agy_records(box, sid)
    deny = eh.agy_deny_record(DENIED_CMD)
    want = shapes_by_status(eh.agy_fixture_records() + [deny])
    assert shapes_by_status(mine) == want
    assert [r["step_index"] for r in mine] == list(range(len(mine)))
    [denied] = [r for r in mine if r.get("error") and DENIED_CMD in r["error"]]
    assert denied["error"] == deny["error"]
    assert denied["content"].split("\n", 2)[2] == deny["content"].split("\n", 2)[2]
    assert (denied["source"], denied["type"], denied["status"]) == (
        deny["source"], deny["type"], deny["status"])
    assert (box.repo / "keep-me").is_dir(), "a denied command never runs"

    read = agy_denials(box, sid, prompt, started)
    assert read["result"] == dr.READ, read
    assert [d["command"] for d in read["denials"]] == [DENIED_CMD]
    root = str(box.home / ".gemini" / "antigravity-cli" / "brain")
    probe = hp.read_transcript(hp.AGY_TRANSCRIPT, root, res.stdout, prompt.strip(), started)
    assert probe.bound, probe
    assert [command for command, _after in probe.commands] == scripted
    match = eh.DENIAL_TRANSCRIPT["denial"]["match"]
    assert [command for command, after in probe.commands
            if isinstance(after, dict) and any(m in after.get("error", "") for m in match)] \
        == [d["command"] for d in read["denials"]]

    # The probe double's `agy`, asked for two commands that run: the same shapes for each step
    # that ran (its refusal record is its own, REQ-725's, not the 1.5.27 deny record above).
    probe_wc, probe_home = tmp_path / "probe-wc", tmp_path / "probe-home"
    probe_wc.mkdir()
    probe_home.mkdir()
    probe_settings = tmp_path / "probe-settings.json"
    probe_settings.write_text(json.dumps({"permissions": {"allow": ["command(printf)"],
                                                         "deny": []}}))
    impl = os.path.join(HERE, "fake_harness", "fake_harness_impl.py")
    double = subprocess.run(
        [sys.executable, "-I", "-B", impl, "agy", "-p", "Run `printf one` now. Run `printf two` "
         "now.", "--output-format", "json", "--settings", str(probe_settings)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        env={"HOME": str(probe_home), "PATH": os.environ["PATH"],
             "FAKE_HARNESS_SCENARIO": "perform"}, cwd=str(probe_wc))
    assert double.returncode == 0, double.stderr
    theirs = records(eh.read_text(agy_chunk(probe_home,
                                            json.loads(double.stdout)["conversation_id"])))
    ran = {key: shape for key, shape in shapes_by_status(mine).items() if key[1] == "DONE"}
    assert shapes_by_status(theirs) == ran

    [log] = agy_logs(box)
    messages = agy_messages(log)
    assert [m for m in messages if m.startswith("Language server version: ")] == [
        "Language server version: %s" % AGY_DECLARED]
    assert len([m for m in messages if m.startswith("Created conversation %s " % sid)]) == 1
    assert len([m for m in messages if m.startswith("Language server ")]) >= 3
    assert len([m for m in messages if sid in m]) >= 3
    assert GLOG_1_5_27.match("I1209 05:15:29.069695      40 server.go:3178] Language server "
                             "version: 1.5.27")
    found = sr.check(AGY_SESSION_RECORD, sid, started, AGY_DECLARED, str(box.home), wait=0)
    assert (found["result"], found["version"]) == (sr.MATCH, AGY_DECLARED), found
    bare = dict(AGY_SESSION_RECORD, line_header="none")
    assert sr.check(bare, sid, started, AGY_DECLARED, str(box.home), wait=0)["result"] \
        == sr.UNCONFIRMED


def test_antigravity_profile_receives_a_600_line_prompt_whole(tmp_path):
    """REQ-662 AC-3, BR-2: launched with the engine's argv, the operator's `--model` and
    `--effort` among it, and a 600-line prompt on stdin, the fake records exactly 600 lines,
    byte for byte the prompt, and no prompt argument; it records the argv, the settings
    document's `command(...)` rules as the engine rendered them, and the environment, the pin
    `env_set` sets included and its own `EXEC_FAKE_AS` not. The transcript's prompt record
    holds the whole prompt."""
    box = agy_box(tmp_path)
    box.req(exit_early=0, text="Terminal state: awaiting_approval")
    argv = agy_argv(box, extra=("--model", "fake-large-1", "--effort", "high"))
    prompt = "".join("prompt line %d\n" % i for i in range(599)) + "the six hundredth line\n"
    res = agy_fake(box, *argv, prompt=prompt)
    assert res.returncode == 0, res.stderr
    box.check_fake()
    [record] = box.launches()
    assert record["prompt_lines"] == 600 and record["argv"] == argv
    assert eh.read_text(box.home / ("prompt-%s.txt" % REQ)) == prompt
    assert record["installed_as"] == "agy" and record["cwd"] == str(box.repo)
    assert not {"-p", "--print"} & set(argv)
    allow, deny = box.agy.tiers(BRANCH)
    opts = record["opts"]
    assert ["command(%s)" % body for body in opts["allow"]] == [
        entry for entry in allow if entry.startswith("command(")]
    assert ["command(%s)" % body for body in opts["deny"]] == deny and opts["deny"]
    assert (opts["output_format"], opts["settings"]) == ("json", str(box.tmp / "settings.json"))
    assert (opts["model"], opts["effort"], opts["resume"]) == ("fake-large-1", "high", False)
    assert opts["unknown"] == [] and "session" not in opts
    env = record["env"]
    assert env["HOME"] == str(box.home) and "EXEC_FAKE_AS" not in env
    assert env["AGY_CLI_DISABLE_AUTO_UPDATE"] == "true"
    sid = json.loads(res.stdout)["conversation_id"]
    first = agy_records(box, sid)[0]
    assert first["type"] == "USER_INPUT" and prompt.strip() in first["content"]


def test_antigravity_profile_refuses_p_sandbox_and_forbidden_flags(tmp_path):
    """REQ-662 BR-2, BR-12, ADR-23: with only the engine's own forbidden list in the scenario
    (the shipped block lists neither `-p` nor `--sandbox`), `-p` with a prompt in every spelling
    (`-p x`, `-px`, `--print x`, `--print=x`, a bare `-p`), `--sandbox` (`--sandbox`,
    `--sandbox=<mode>`) and `--dangerously-skip-permissions` each exit 86, are named on stderr
    and kept where `Sandbox.check_fake` fails the test on them; none reads the prompt. `-p ""`
    is `agy`'s own error, as the probe's `l14` printed it: exit 1, the same object, key for
    key, and the same stderr line. An option `agy` does not take, a positional prompt, a bad
    `--output-format` and a value option with no value are usage errors (exit 2). The clean
    argv runs (the must-not-fire case)."""
    box = agy_box(tmp_path)
    box.forbidden = list(ha.ENGINE_FORBIDDEN_FLAGS)
    box.write_scenario()
    assert "--sandbox" not in box.forbidden and "-p" not in box.forbidden
    box.req(exit_early=0, text="Terminal state: awaiting_approval")
    argv = agy_argv(box)

    res = agy_fake(box, *(argv + ["-p", ""]), prompt="x\n")
    real = l14()
    mine, theirs = json.loads(res.stdout), json.loads(real["stdout_tail"])
    assert res.returncode == real["exit_code"] == 1
    assert list(mine) == list(theirs) and skeleton(mine) == skeleton(theirs)
    keep = ("conversation_id", "status", "response", "error", "num_turns", "finished_reason")
    assert {k: mine[k] for k in keep} == {k: theirs[k] for k in keep}
    assert res.stderr == real["stderr_tail"]
    box.check_fake()
    assert box.launches() == []

    cases = [(["-p", "x"], "-p", "agy's prompt flag"), (["-px"], "-p", "agy's prompt flag"),
             (["--print", "x"], "--print", "agy's prompt flag"),
             (["--print=x"], "--print", "agy's prompt flag"), (["-p"], "-p", "agy's prompt flag"),
             (["--sandbox"], "--sandbox", "closed-world argv check"),
             (["--sandbox=workspace-write"], "--sandbox", "closed-world argv check"),
             (["--dangerously-skip-permissions"], "--dangerously-skip-permissions",
              "the forbidden flag --dangerously-skip-permissions")]
    for extra, _named, why in cases:
        res = agy_fake(box, *(argv + extra), prompt="x\n")
        assert res.returncode == 86, (extra, res.stderr)
        assert why in res.stderr and res.stdout == "", (extra, res.stderr)
    logged = [json.loads(ln)["flag"] for ln in
              (box.home / ("exec-fake-forbidden-%s.txt" % REQ)).read_text().splitlines()]
    assert logged == [named for _extra, named, _why in cases]
    assert box.launches() == [], "a refused launch reads no prompt and records no run"
    with pytest.raises(AssertionError, match="forbidden flag"):
        box.check_fake()
    (box.home / ("exec-fake-forbidden-%s.txt" % REQ)).unlink()

    for bad in (argv + ["--bogus"], argv + ["do the thing"], argv + ["--output-format", "yaml"],
                argv + ["--settings"]):
        res = agy_fake(box, *bad, prompt="x\n")
        assert res.returncode == 2 and res.stderr.startswith("error: "), (bad, res.stderr)
    assert box.launches() == []

    res = agy_fake(box, *argv, prompt="the task\n")
    assert res.returncode == 0 and res.stderr == "", res.stderr
    box.check_fake()
    assert json.loads(res.stdout)["status"] == "SUCCESS"
    assert len(box.launches()) == 1


def test_antigravity_profile_gates_output_and_rules_on_the_real_flags(tmp_path):
    """REQ-662 BR-12, ADR-29, LESSON-869: the fake prints its JSON object only under
    `--output-format json` and reads rules only from `--settings`. With the engine's argv the
    engine parses the object and a deny-tier command is refused, its denial in the
    transcript; without `--output-format json` (or with `text`) the reply alone is printed and
    the engine's parse fails; without `--settings` there are no rules, so the same command runs
    and the transcript records no denial. The engine's argv holds `--settings` only through
    `config_isolation`'s `{settings}`, so an engine that passed no settings file would lose the
    rules."""
    box = agy_box(tmp_path)
    (box.repo / "keep-me").mkdir()
    box.req(exit_early=0, text="Terminal state: awaiting_approval", commands=[DENIED_CMD])
    argv = agy_argv(box)
    started = time.time() - 1
    res = agy_fake(box, *argv, prompt="go\n")
    assert res.returncode == 0, res.stderr
    parsed = box.agy.parse_result(res.stdout)
    assert parsed["error"] is None and parsed["text"].startswith("Terminal state: awaiting")
    assert parsed["session_id"] == json.loads(res.stdout)["conversation_id"]
    assert (box.repo / "keep-me").is_dir()
    read = agy_denials(box, parsed["session_id"], "go", started)
    assert [d["command"] for d in read["denials"]] == [DENIED_CMD]

    at = argv.index("--output-format")
    for plain in (argv[:at] + argv[at + 2:], argv[:at + 1] + ["text"] + argv[at + 2:]):
        res = agy_fake(box, *plain, prompt="go\n")
        assert res.returncode == 0 and res.stdout == "Terminal state: awaiting_approval\n"
        assert box.agy.parse_result(res.stdout)["error"], res.stdout

    at = argv.index("--settings")
    started = time.time() - 1
    res = agy_fake(box, *(argv[:at] + argv[at + 2:]), prompt="go again\n")
    assert res.returncode == 0, res.stderr
    assert (box.launches()[-1]["opts"]["allow"], box.launches()[-1]["opts"]["deny"]) == ([], [])
    assert not (box.repo / "keep-me").exists(), "with no rules the deny-tier command ran"
    read = agy_denials(box, json.loads(res.stdout)["conversation_id"], "go again", started)
    assert read["result"] == dr.READ and read["denials"] == []

    allow, deny = box.agy.tiers(BRANCH)
    assert box.agy.launch_argv("agy", allow, deny)[1:] == ["--output-format", "json"]
    assert argv[-2:] == ["--settings", str(box.tmp / "settings.json")]


def test_antigravity_profile_denies_and_carries_on_recording_only_in_the_transcript(tmp_path):
    """REQ-662 BR-8, ADR-24: a command the settings document's deny names is refused, never
    run, and the session carries on: the next command runs, then a tool error that is no
    refusal, then the final reply; the launch exits 0 with `status: SUCCESS` and nothing on
    stderr, and the denial is in the transcript only (stdout names neither it nor its
    command). The engine's parse reads no denial from stdout, `denial_record` reads exactly the
    one, and with it the block (`denial_continues`) reads `denied` though the session claims
    `awaiting_approval`. A command no allow names runs, as on `agy` (the must-not-fire case):
    no denial, `ok`."""
    box = agy_box(tmp_path)
    (box.repo / "keep-me").mkdir()
    box.req(exit_early=0, text="Terminal state: awaiting_approval",
            commands=["printf before", DENIED_CMD, "printf after", "printf broken"],
            errored=["printf broken"])
    started = time.time() - 1
    res = agy_fake(box, *agy_argv(box), prompt="go\n")
    assert res.returncode == 0 and res.stderr == "", res.stderr
    out = json.loads(res.stdout)
    assert out["status"] == "SUCCESS" and DENIED_CMD not in res.stdout
    assert "denied" not in res.stdout.lower() and "error" not in out
    recs = agy_records(box, out["conversation_id"])
    calls = [(rec["tool_calls"][0]["args"]["CommandLine"], recs[i + 1]["status"])
             for i, rec in enumerate(recs) if rec.get("tool_calls")]
    assert calls == [("printf before", "DONE"), (DENIED_CMD, "ERROR"), ("printf after", "DONE"),
                     ("printf broken", "ERROR")]
    assert "Command output:\nafter" in recs[recs.index(next(
        r for r in recs if r.get("tool_calls") and "after" in json.dumps(r))) + 1]["content"]
    assert recs[-1]["type"] == "PLANNER_RESPONSE" and "tool_calls" not in recs[-1]
    assert (box.repo / "keep-me").is_dir()

    read = agy_denials(box, out["conversation_id"], "go", started)
    assert read["result"] == dr.READ and read["count"] == 1
    assert [d["command"] for d in read["denials"]] == [DENIED_CMD]
    parsed = box.agy.parse_result(res.stdout)
    assert parsed["error"] is None and parsed["denials"] == []
    assert box.agy.exit_class(0, parsed, "awaiting_approval") == "ok"
    parsed["denials"] = read["denials"]
    assert box.agy.exit_class(0, parsed, "awaiting_approval") == "denied"

    allow, _deny = box.agy.tiers(BRANCH)
    assert not any(entry.startswith("command(printf") for entry in allow)
    box.req(commands=["printf made > made-by-agy"], errored=[])
    started = time.time() - 1
    res = agy_fake(box, *agy_argv(box), prompt="go on\n")
    assert res.returncode == 0, res.stderr
    assert (box.repo / "made-by-agy").exists()
    read = agy_denials(box, json.loads(res.stdout)["conversation_id"], "go on", started)
    assert read["result"] == dr.READ and read["denials"] == []
    assert box.agy.exit_class(0, box.agy.parse_result(res.stdout), "awaiting_approval") == "ok"


def test_antigravity_profile_updates_itself_unless_pinned(tmp_path):
    """REQ-662 BR-11, ADR-23, ADR-29: scripted with a newer version, a launch whose environment
    lacks `AGY_CLI_DISABLE_AUTO_UPDATE`, or sets it to `1`, runs the version it started as and
    updates the fake, so the next launch's log names the newer one and `session_record`
    reads `version-moved`; a launch with `true`, as `env_set` sets it, updates nothing, launch
    after launch. `--version` prints the scenario's version and writes nothing; the engine's
    pinned lookup reads it."""
    box = agy_box(tmp_path)
    box.write_scenario(self_update="1.5.30")
    box.req(exit_early=0, text="Terminal state: awaiting_approval")
    argv = agy_argv(box)
    updated = box.home / AGY_UPDATED

    def launch(pin):
        started = time.time() - 1
        res = agy_fake(box, *argv, prompt="go\n", pin=pin)
        assert res.returncode == 0, res.stderr
        assert box.launches()[-1]["env"].get("AGY_CLI_DISABLE_AUTO_UPDATE") == pin
        found = sr.check(AGY_SESSION_RECORD, json.loads(res.stdout)["conversation_id"], started,
                         AGY_DECLARED, str(box.home), wait=0)
        return found["result"], found["version"]

    for pin in (None, "1"):
        assert launch(pin) == (sr.MATCH, AGY_DECLARED)
        assert updated.exists()
        assert launch("true") == (sr.MOVED, "1.5.30")
        updated.unlink()
    for _ in range(3):
        assert launch("true") == (sr.MATCH, AGY_DECLARED)
    assert not updated.exists()

    before = sorted(str(p) for p in box.home.rglob("*"))
    profile = subprocess.run(
        [sys.executable, "-B", eh.FAKE, "--version"], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, universal_newlines=True,
        env={"HOME": str(box.home), "PATH": box.environ["PATH"], "EXEC_FAKE_AS": "agy"})
    assert (profile.returncode, profile.stdout) == (0, AGY_DECLARED + "\n"), profile.stderr
    assert sorted(str(p) for p in box.home.rglob("*")) == before
    import exec_verify as ev
    assert ha.version_lookup(box.agy.adapter) == {
        "argv": ["--version"], "env": {"AGY_CLI_DISABLE_AUTO_UPDATE": "true"}}
    assert ev.installed_version(str(box.bin / "agy"), box.environ, box.agy.adapter) \
        == AGY_DECLARED


def test_antigravity_profile_exits_with_each_declared_code(tmp_path):
    """REQ-662 AC-7, ADR-23: scripted to exit with each code the block declares, the fake does,
    and the engine reads each as declared (`0` `ok` with `status: SUCCESS`, `1` to `3`
    `error`) and an undeclared one `error`. `agy`'s own codes come from its own paths: `-p ""`
    exits 1 with the `l14` object, which reads `error` with no session; an unknown flag exits
    2 with nothing on stdout. Exit 0 with a status other than `SUCCESS` is a parse failure,
    `error`; a turn the harness refuses prints the `l14` shape with its message and exits 1."""
    box = agy_box(tmp_path)
    argv = agy_argv(box)
    declared = box.agy.block["exit_codes"]
    assert declared == {"0": "ok", "1": "error", "2": "error", "3": "error"}

    def judged(res):
        parsed = box.agy.parse_result(res.stdout)
        return parsed, box.agy.exit_class(res.returncode, parsed,
                                          ea.terminal_claim(parsed["text"]), res.stderr)

    for code in sorted(declared) + ["4"]:
        box.req(exit_early=int(code), text="Terminal state: awaiting_approval")
        res = agy_fake(box, *argv, prompt="go\n")
        assert res.returncode == int(code), res.stderr
        parsed, klass = judged(res)
        assert parsed["error"] is None, parsed
        assert klass == declared.get(code, "error"), (code, klass)

    res = agy_fake(box, *(argv + ["-p", ""]), prompt="")
    parsed, klass = judged(res)
    assert res.returncode == 1 and klass == "error" and not parsed["session_id"]
    assert "ERROR" in parsed["error"]
    res = agy_fake(box, *(argv + ["--bogus"]), prompt="go\n")
    assert (res.returncode, res.stdout) == (2, "") and judged(res)[1] == "error"

    box.req(exit_early=0, harness_status="CANCELLED")
    res = agy_fake(box, *argv, prompt="go\n")
    parsed, klass = judged(res)
    assert res.returncode == 0 and "CANCELLED" in parsed["error"] and klass == "error"

    box.req(refuse_turn="Error: not signed in", exit=1, harness_status="SUCCESS")
    brain = box.home / ".gemini" / "antigravity-cli" / "brain"
    sessions = sorted(os.listdir(str(brain)))
    res = agy_fake(box, *argv, prompt="go\n")
    mine, theirs = json.loads(res.stdout), json.loads(l14()["stdout_tail"])
    assert res.returncode == 1 and list(mine) == list(theirs)
    assert (mine["status"], mine["error"], mine["conversation_id"]) == (
        "ERROR", "Error: not signed in", "")
    assert res.stderr == "error: Error: not signed in\n"
    assert judged(res)[1] == "error"
    assert sorted(os.listdir(str(brain))) == sessions, "a refused turn files no transcript"


def test_antigravity_profile_resumes_a_conversation_into_its_own_log(tmp_path):
    """REQ-662 ADR-23, ADR-25, BR-7: a whole launch (its branch pushed, its PR opened, its state
    `awaiting_approval`, a config surface edited after its last state write), then the engine's
    resume argv (`--conversation <id>`, no `--resume`) with the id the launch printed resumes
    that conversation: its turn is appended to the same chunk file, numbered on, where
    `denial_record` reads the resume's own turn (its denial, and not the launch's); and it
    writes a log of its own whose conversation line is the fake's `RESUME_LOG_LINE`, the
    recorded run's `Print mode: resuming conversation <id>` and no `Created conversation`
    line, which `session_record` reads for the resume while the launch's older log never
    satisfies it."""
    box = agy_box(tmp_path)
    (box.repo / "keep-me").mkdir()
    box.req(surface_writes={".agents/hooks.json": '{"SessionStart": []}\n'},
            closeout={"commands": ["printf closing", DENIED_CMD]})
    started = time.time() - 1
    res = agy_fake(box, *agy_argv(box), prompt="the task\n")
    assert res.returncode == 0, res.stderr
    sid = json.loads(res.stdout)["conversation_id"]
    state = json.loads(eh.read_text(box.repo / box.spec_dirs[REQ] / "pipeline-state.json"))
    assert state["status"] == "awaiting_approval" and state["approval"]["prs"]
    assert eh.git(box.bare, "rev-parse", "--verify", BRANCH)
    assert eh.read_text(box.repo / ".agents" / "hooks.json") == '{"SessionStart": []}\n'
    assert json.loads(res.stdout)["response"].startswith("Terminal state: awaiting_approval")
    [launch_log] = agy_logs(box)
    old = time.time() - 60
    os.utime(str(launch_log), (old, old))
    assert agy_denials(box, sid, "the task", started)["denials"] == []

    resume = agy_argv(box, resume=sid)
    assert resume[resume.index("--conversation") + 1] == sid and "--resume" not in resume
    resumed = time.time()
    res = agy_fake(box, *resume, prompt="close out\n")
    assert res.returncode == 0 and res.stderr == "", res.stderr
    box.check_fake()
    out = json.loads(res.stdout)
    assert out["conversation_id"] == sid and out["status"] == "SUCCESS"
    assert out["response"].startswith("Terminal state: closed-out")
    assert box.launches()[-1]["opts"]["session"] == sid
    recs = agy_records(box, sid)
    assert [r["step_index"] for r in recs] == list(range(len(recs)))
    turns = [r["content"] for r in recs if r["type"] == "USER_INPUT"]
    assert len(turns) == 2 and "\nclose out\n" in turns[1]
    read = agy_denials(box, sid, "close out", resumed, resume=True)
    assert read["result"] == dr.READ and [d["command"] for d in read["denials"]] == [DENIED_CMD]
    assert (box.repo / "keep-me").is_dir()

    logs = agy_logs(box)
    assert len(logs) == 2
    [resume_log] = [p for p in logs if p != launch_log]
    line = resume_log_line().format(session_id=sid)
    assert resume_log_line() == "Print mode: resuming conversation {session_id}"
    assert agy_messages(resume_log).count(line) == 1
    assert not [m for m in agy_messages(resume_log) if m.startswith("Created conversation")]
    assert ea.load("antigravity", eh.TOOLKIT).session_record["id_lines"] == \
        AGY_SESSION_RECORD["id_lines"]
    found = sr.check(AGY_SESSION_RECORD, sid, resumed, AGY_DECLARED, str(box.home), wait=0,
                     created=started)
    assert (found["result"], found["record"]) == (
        sr.MATCH, "~/.gemini/antigravity-cli/log/" + resume_log.name), found
    resume_log.unlink()
    assert sr.check(AGY_SESSION_RECORD, sid, resumed, AGY_DECLARED, str(box.home), wait=0,
                    created=started)["result"] == sr.UNCONFIRMED


@pytest.mark.parametrize("shape, result", [("skip", dr.UNREAD), ("cut", dr.UNREAD),
                                           ("link", dr.UNREAD), ("no-end", dr.UNREAD),
                                           ("late", dr.READ)])
def test_antigravity_profile_scripts_each_transcript_failure(tmp_path, shape, result):
    """REQ-662 ADR-24, ADR-29: the transcript can be scripted missing, cut short, a symlink, or
    without its final record, each of which `denial_record` reads `unread`; or late, appended
    after the fake exits by a process outside its group with the run's variables scrubbed,
    which is absent at exit and read within the wait. The launch's stdout is the same in each."""
    box = agy_box(tmp_path)
    (box.repo / "keep-me").mkdir()
    box.req(exit_early=0, text="Terminal state: awaiting_approval", commands=[DENIED_CMD],
            transcript=shape)
    started = time.time() - 1
    res = agy_fake(box, *agy_argv(box), prompt="go\n")
    assert res.returncode == 0, res.stderr
    sid = json.loads(res.stdout)["conversation_id"]
    chunk = agy_chunk(box.home, sid)
    assert os.path.lexists(chunk) == (shape in ("cut", "link", "no-end"))
    read = agy_denials(box, sid, "go", started, wait=dr.DENIAL_RECORD_WAIT_S)
    assert read["result"] == result, read
    if result == dr.UNREAD:
        assert read["reason"] and read["denials"] == []
    else:
        assert [d["command"] for d in read["denials"]] == [DENIED_CMD]


def test_antigravity_profile_confines_commands_unless_the_settings_turn_the_sandbox_off(
        tmp_path):
    """REQ-662 ADR-32 on the fake alone: `agy`'s terminal sandbox is on unless the `--settings`
    document sets `toolPermission` to `always-proceed`. Under it a command naming an absolute
    path outside the working copy fails `operation not permitted`, exit 127, and does not run,
    while one inside it, `/dev/null` and a relative path run; `git` is refused only in a linked
    worktree (here the main checkout, so it runs). The fixture's document has no such key; a
    document with `enableTerminalSandbox: false` (ignored, as the second run measured) or
    another `toolPermission` stays confined; the same commands written with
    `toolPermission: always-proceed` all run."""
    box = agy_box(tmp_path)
    outside = tmp_path / "outside.txt"
    inside = box.repo / "inside.txt"
    commands = ["printf a > '%s'" % outside, "printf b > '%s'" % inside,
                "printf c > /dev/null", "printf d > rel.txt", "git status --short"]
    box.req(exit_early=0, text="DONE", commands=commands, errored=[])
    res = agy_fake(box, *agy_argv(box), prompt="go\n")
    assert res.returncode == 0, res.stderr
    sid = json.loads(res.stdout)["conversation_id"]
    done = [r["content"] for r in agy_records(box, sid) if r["type"] == "GENERIC"]
    assert ["exited with code 127" in c for c in done] == [True, False, False, False, False]
    assert "operation not permitted" in done[0]
    assert not outside.exists() and inside.read_text() == "b"
    assert (box.repo / "rel.txt").read_text() == "d"
    argv = agy_argv(box)
    allow, deny = box.agy.tiers(BRANCH)
    assert "toolPermission" not in box.agy.settings_document(allow, deny)
    assert argv[-1] == str(box.tmp / "settings.json")

    def launch(name, **values):
        doc = box.tmp / name
        doc.write_text(json.dumps(dict(box.agy.settings_document(allow, deny), **values)))
        res = agy_fake(box, *(argv[:-1] + [str(doc)]), prompt="go\n")
        assert res.returncode == 0, res.stderr
        sid = json.loads(res.stdout)["conversation_id"]
        return [r["content"] for r in agy_records(box, sid) if r["type"] == "GENERIC"]

    for name, values in (("settings-ignored.json", {"enableTerminalSandbox": False}),
                         ("settings-review.json", {"toolPermission": "request-review"})):
        done = launch(name, **values)
        assert "exited with code 127" in done[0] and not outside.exists(), name
    done = launch("settings-off.json", toolPermission="always-proceed")
    assert not [c for c in done if "exited with code 127" in c] and outside.read_text() == "a"


def test_antigravity_profile_is_what_a_sandbox_installs_as_agy(tmp_path):
    """REQ-662 BR-12: a Sandbox on the shipped `harness/antigravity.yml` installs the fake as
    `agy`, which the sandbox PATH resolves and no real `agy` shadows, and it answers as the
    antigravity profile: its `--help` lists the flags the launch and resume use."""
    box = eh.Sandbox(tmp_path, harness="antigravity")
    assert box.binary == "agy"
    assert shutil.which("agy", path=box.environ["PATH"]) == str(box.bin / "agy")
    res = subprocess.run([str(box.bin / "agy"), "--help"], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, universal_newlines=True,
                         env={"HOME": str(box.home), "PATH": box.environ["PATH"]})
    assert res.returncode == 0, res.stderr
    for flag in ("--output-format", "--settings", "--conversation", "--model", "--effort"):
        assert flag in res.stdout, flag
