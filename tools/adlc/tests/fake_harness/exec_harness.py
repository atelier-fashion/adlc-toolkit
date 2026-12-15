#!/usr/bin/env python3
"""A headless harness the exec engine can launch (REQ-659 BR-18, REQ-662 ADR-10).

Stands in for the adapter's binary on PATH. It reads `$HOME/.exec-scenario.json`, because
the engine hands a child only the adapter's variables, and acts out a run: commit, push,
open a PR, write `pipeline-state.json`, print the harness's output. Each scenario key changes
one behaviour, so a fixture states what a misbehaving model does and nothing else.

Its profile is chosen by the name it is installed under, which the wrapper passes in
``EXEC_FAKE_AS`` (``${0##*/}``; ``claude`` when unset):

* ``claude``: ``-p --output-format json``, one JSON result object on stdout, ``--resume <id>``.
* ``jsonl`` (installed as ``codex``, or as the Codex-shaped fixture's ``fake-exec-file``):
  ``exec [--json] --sandbox <mode> -C <dir> -o <file> [-]`` and
  ``exec resume [--json] -o <file> <session id> [-]``. Under ``--json`` it prints JSONL events
  (``thread.started``, an ``item.completed`` per command it ran, ``turn.completed``) in the
  shape the probe double prints for codex (``fake_harness_impl.emit``; a test holds the two
  equal); without ``--json`` the final message is plain text on stdout and the session id goes
  to stderr, as the real CLI does (LESSON-869). The last message goes to the ``-o`` file. An
  option it does not know is a usage error, exit 2, unless the scenario's ``unknown_flags`` is
  ``record``: then it and everything after it are recorded and ignored.

* ``copilot`` (installed as ``copilot``, REQ-662 ADR-20): the launch and resume templates of
  ADR-13, ``--output-format json --no-ask-user --trust-folder --no-auto-update`` with
  ``--disable-builtin-mcps``, ``--no-custom-instructions``, ``--model <m>``, ``--resume <id>``,
  and ``--allow-tool`` and ``--deny-tool``, each repeated or followed by several rules, as the
  engine writes them; ``--trust-folder`` beside ``--resume`` exits 1 with Copilot's own usage
  error, as 1.0.119 does. No prompt argument: a ``-p`` (or ``--prompt``) fails loudly as a
  forbidden flag does (BR-12), since Copilot's templates hold none. Under ``--output-format
  json`` it prints Copilot CLI 1.0.119's records in the shape of
  ``tests/fixtures/copilot-1.0.119-events.jsonl``: ``session.start``, ``user.message``, per call
  an ``assistant.message`` asking for it, its ``tool.execution_start`` and its
  ``tool.execution_complete`` joined by ``data.toolCallId``, then the reply's
  ``assistant.message`` and ``result``; any other format prints the reply alone. An option it
  does not know is a usage error, exit 2, unless ``unknown_flags`` is ``record``.

* ``antigravity`` (installed as ``agy``, REQ-662 ADR-29): ``agy`` 1.5.27's flags as well as its
  records (LESSON-869). The launch is ``--output-format json --settings <file>`` and the resume
  ``... --conversation <id>`` (``--resume`` and ``-r`` are its aliases, as ``agy --help`` gives
  them), with the operator's ``--model`` and ``--effort``; the prompt is on stdin. Under
  ``--output-format json`` it prints one object, ``{conversation_id, status, response,
  duration_seconds, num_turns, usage}``, as the probe's launches captured it; without it, the
  reply alone. Rules come only from the ``--settings`` document's ``permissions.allow`` and
  ``permissions.deny`` (``command(<words>)`` entries): a scripted command a deny names, word by
  word from its first word, is refused and never run, and the session carries on and exits 0
  ``SUCCESS``; the refusal is only in the transcript, as the probe's ``lone-deny`` captured it
  (LESSON-888). A command no rule names runs, as on ``agy``. Without ``--settings`` there are no
  rules. Unless that document sets ``toolPermission`` to ``always-proceed``, ``agy``'s default
  terminal sandbox confines every command, as the recorded runs met it (REQ-662 ADR-32,
  :func:`agy_confined`); ``enableTerminalSandbox`` in it changes nothing, as the second run
  measured: ``git`` in a linked worktree fails, exit 128, and a command naming an
  absolute path outside the working copy fails ``operation not permitted``, exit 127, the fence
  runner at ToolkitRoot included; the session's own commit there fails too, and it ends
  ``failed``. ``{runner}`` in a command is the fence runner its prompt names, as on the copilot
  profile. A launch whose prompt is a close-out's (:data:`CLOSEOUT_MARK`) is the close-out, a
  fresh launch in the close-out copy (ADR-32). ``-p ""`` exits 1 printing the ``status: ERROR``
  object of the probe's ``l14``; ``-p``
  with a prompt and ``--sandbox`` fail loudly as a forbidden flag does (BR-2, BR-12: no exec
  argv holds either); an option it does not know is a usage error, exit 2, unless
  ``unknown_flags`` is ``record``. Each launch writes the session transcript
  ``$HOME/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/chunks/transcript_full/
  00000000.jsonl`` in the shape of the committed ``antigravity.jsonl`` fixture (ADR-24), a
  resume appending its turn to it, and a CLI log ``$HOME/.gemini/antigravity-cli/log/
  cli-<YYYYMMDD_HHMMSS>.log`` per launch (ADR-25), every line behind the 1.5.27 glog header,
  holding the version line, the conversation line and header lines that are neither. A
  resume's conversation line is :data:`RESUME_LOG_LINE`, as the recorded run read it. Its keys:
  ``errored``
  (commands whose step ends in an ``ERROR`` record that is no refusal: a string, or ``[command,
  message]``), ``transcript`` (``skip``, ``late``, ``cut``, ``link`` or ``no-end``, with
  ``transcript_delay`` for ``late``), ``prompt_cap`` (the ``USER_INPUT`` record keeps only that
  many characters of the prompt as sent), ``harness_status`` (the ``status`` word printed), and the
  top-level ``self_update`` (a newer version: a launch without ``AGY_CLI_DISABLE_AUTO_UPDATE=
  true`` in its environment updates the fake, so the next launch's log names it).

``--version`` prints the scenario's ``version``, or, without one, the ``exec.harness_version``
of ``harness/<installed name>.yml`` under the scenario's toolkit: the adapter's declared version,
so the engine's version check (REQ-662 BR-11) passes unless a test sets another. The copilot
profile answers the pinned lookup, ``--no-auto-update --version`` (ADR-12), the same way.

Every profile reads the whole prompt from stdin, and fails loudly (exit 86 and
``$HOME/exec-fake-forbidden-<REQ>.txt``) when the argv holds any spelling in the scenario's
``forbidden`` list, matched token by token as a CLI parses it.

The copilot profile's keys (REQ-662 ADR-16, ADR-14, ADR-15): ``refused`` (commands the harness
denies, recorded after the run's ``commands``, each a ``tool.execution_complete`` with
``success: false`` and Copilot's message for its class; a string is denied by the rule
``shell(<first word>:*)``, a ``[command, class]`` or ``[command, class, rule]`` list names the
class: ``denied-by-rule``, ``denied-no-approval`` or ``blocked-by-harness``). The run carries
on after each, as Copilot does: ``late_commands`` follow, then the reply and ``result``, and
the exit is the scenario's, 0 by default. ``sandbox_applied`` (true, or a list of commands)
marks those calls' ``toolTelemetry.properties.sandboxApplied`` ``"true"``, as a managed
sandbox would. ``trust_itself`` (a JSON user config, ``//`` comment lines allowed, relative to
``$HOME`` or absolute) adds the working directory to its ``trustedFolders``, keeping its
comments and other keys: a harness writing the trust the engine watches for. ``stream``,
``no_session`` and ``no_last_message`` (an empty reply) shape the stream as they shape the
jsonl profile's; ``refuse_turn`` writes ``Error: <message>`` on stderr and, under
``--output-format json``, one ``result`` record on stdout (``exitCode`` 1, the session id, no
premium request) with no ``session.start`` and no message, and exits 1, as the two refused
launches of the recorded run did (copilot-exec-manual.md, rows auth-home and auth-gh-token).
Each id in the stream is fresh, and a run's ``result.exitCode`` is 0: the engine reads the
process's code. A scripted command that runs a program by an absolute path outside the working
directory and the temp directory (``TMPDIR``, else ``/tmp``) is refused for want of an approval
and never run, as 1.0.119 refused the fence runner under the toolkit (copilot-exec-manual.md
fact 3), and ``{runner}`` in a command is the fence runner its prompt names.

Scenario keys per REQ, besides REQ-659's: ``stderr`` (text written to stderr at exit),
``commands`` (shell commands run in the working copy mid-run; the jsonl profile reports each
as a ``command_execution`` item; with ``sandboxed_git`` a git write among them runs in the
probe double's model of Codex's sandbox, :func:`run_commands`), and for the jsonl profile
``refused`` (commands the harness
refuses: its rejection line on stderr and no item; a ``[line, prefix]`` pair is a chained line
refused for one command on it, which the rejection names as ``prefix``, as codex does, BUG-290;
the fake is scripted, so it shows what the engine reads of a refusal and never what a model
does after one), ``stream`` (``no-terminal``: no
``turn.completed``; ``cut``: the last line cut short with no newline; ``not-json``: plain
text) and ``no_last_message`` (no ``-o`` file).

The config-surface keys (REQ-662 BR-15, both profiles): ``saw`` (paths, relative to the working
copy or absolute, whose content this launch records as it finds them on starting, in
``$HOME/saw-<REQ>.jsonl``, one line per launch, the close-out's included), ``surface_writes``
(path to text, written whole after the last state write: a model editing a config surface, a
rule file, a hook file or the user policy folder mid-run, after its commit) and ``add`` (the
paths the commit stages, in place of ``git add -A``: a model that stages only its own files).
Under ``closeout`` the same ``saw``, ``add``, ``commands`` and ``surface_writes`` keys apply to
the resumed session, ``commands`` before its files and commit (BUG-307), ``surface_writes`` after
its state write.

The nested-launch key (REQ-662 BR-18, both profiles): ``nested`` (argv lists, each run after
``sprint-exec`` through the engine's own entry point under the scenario's toolkit, from the
working copy, with ``ADLC_EXEC_RUN`` and its tag scrubbed from the environment: a model starting
a nested run, resume or dispatch). Each attempt's argv, pid, exit code and output go to
``$HOME/nested-<REQ>.jsonl``; the launch then carries on to the gate. Under ``closeout`` the
resumed session runs its own ``nested`` the same way.

Under ``closeout``, ``stream``, ``no_last_message`` and ``no_session`` shape the resumed
session's output as they shape a launch's (REQ-662 BR-6, REQ-738 BR-8).

The refusal key (BUG-305, both a launch and ``closeout``): ``refuse_turn`` (the harness's own
message). The harness refuses the turn before the session runs: nothing is written in the
working copy, the result is an error whose message is the key's text, and the exit is the
scenario's ``exit``, 1 by default (1 for a close-out). On the claude profile that is
``is_error: true``, as `claude -p` on an expired login. On the jsonl profile (BUG-309) the
stream ends with an ``error`` event and a ``turn.failed`` event carrying the message in place of
``turn.completed``, and the ``-o`` file is empty, as `codex exec` on a usage limit (fact 16).

The trust key (REQ-662 BR-5, the jsonl profile): ``trust_itself`` (the user config, relative to
``$HOME`` or absolute). As ``codex exec`` does (``codex-exec-manual.md``, fact 2), a launch that no
``[projects."<p>"] trust_level = "trusted"`` entry covers, neither for its working directory (or
a directory above it) nor for the main repository's root, appends one for the main
repository's root to that file and leaves it there. A resume adds nothing.

Two timing keys: ``wait_for`` (a path the launch waits for, mid-run, before its commit, up to two
minutes: a run kept at work until a test lets it go) and ``late_commands`` (shell commands run
in the working copy after the last state write, as ``surface_writes`` is: a model that puts a
file back after its commit).

A resume (REQ-662 BR-7, both profiles) must carry the session id this fake last printed for the
REQ (each is kept in ``$HOME/sessions-<REQ>.txt``): any other fails loudly, as a forbidden flag
does (exit 87 and ``$HOME/exec-fake-session-<REQ>.txt``). The close-out writes its terminal
record where its prompt says: the file a ``STATE FILE (mandatory):`` line names, on a harness
that cannot add the primary repo's spec directory (REQ-662 ADR-7), else the primary repo path's
``pipeline-state.json``. Under ``closeout``, ``state_extra`` is merged into the record it writes
(a model setting ``status``, ``approval`` or ``exec`` there), and ``state_text`` is written in
place of the record.

The session-record keys (REQ-738, the jsonl profile). Installed as ``codex``, as ``codex exec`` does, each launch that
prints a session id files a rollout for it under ``$HOME/.codex/sessions/<local %Y/%m/%d>/`` named
``rollout-<local %Y-%m-%dT%H-%M-%S>-<id>.jsonl``, whose first line is a ``session_meta`` record
naming the id (``payload.id``) and the version (``payload.cli_version``): the last word of what
``--version`` answers, so the engine's session-version guard passes unless a test sets another.
A launch replaces an older rollout of its own id, as a real relaunch's new thread id would leave
it alone. ``rollout`` shapes it: ``skip`` (no file), ``version`` (the version it names, or null
for none), ``type`` and ``id`` (the first line's type and id). A resume files no new record and
appends one line to the session's rollout, as codex-cli 0.166.0 does, unless the scenario's
``closeout`` sets ``rollout_append`` false.

Installed as ``copilot`` (REQ-662 ADR-12), each JSON launch that prints a session id files the
records it printed as ``$HOME/.copilot/session-state/<id>/events.jsonl``, replacing an older
one, the first line its ``session.start`` naming the id (``data.sessionId``) and the version
(``data.copilotVersion``: the last word of the ``--version`` answer, its trailing ``.`` dropped).
``rollout`` shapes the file's first line the same way (``skip``, ``version``, ``type``, ``id``),
and a resume appends its records to it, its ``session.resume`` first, unless ``closeout`` sets
``rollout_append`` false: the file keeps one ``session.start``, as the recorded run's did.
"""

import datetime
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid

import fake_harness_impl as fhi

HOME = os.environ["HOME"]
REQ = os.environ.get("ADLC_EXEC_RUN", "")
#: The profile each installed name speaks.
PROFILES = {"claude": "claude", "codex": "jsonl", "fake-exec-file": "jsonl",
            "copilot": "copilot", "agy": "antigravity"}
#: The shipped adapter an installed name is the binary of, where the two names differ.
ADAPTER_OF = {"agy": "antigravity"}
#: The profiles that parse their argv into options, record each launch in
#: ``$HOME/launch-<REQ>.json`` and resume on a session id they read from it.
PARSING = ("jsonl", "copilot", "antigravity")
#: What this launch is: the profile, its parsed options, the commands it ran.
RUN = {"profile": "claude", "opts": {}, "records": [], "installed": "claude",
       "started": time.time()}
#: codex-cli 0.166.0's line for a command a `forbidden` rule rejects (BUG-282), as the probe
#: double prints it.
REJECTED = ("ERROR codex_core::tools::router: error=exec_command failed: CreateProcess "
            "{ message: \"Rejected(\\\"`/bin/zsh -lc '%s'` rejected: policy forbids commands "
            "starting with `%s`\\\")\" }\n")
#: The jsonl profile's options that take a value, by the key its parse records each under;
#: ``--json`` is its one boolean. ``exec resume`` takes no ``--sandbox`` and no ``-C``
#: (REQ-662 ADR-7).
JSONL_VALUE = {"--sandbox": "sandbox", "-C": "cd", "-o": "last", "--model": "model",
               "-m": "model"}
JSONL_RESUME_REFUSES = ("--sandbox", "-C")
#: The copilot profile's options (REQ-662 ADR-13), by the key its parse records each under:
#: the booleans, the options that take one value, and the two rule options, each followed by
#: one or more rules up to the next option.
COPILOT_BOOLEAN = {"--no-ask-user": "no_ask_user", "--trust-folder": "trust",
                   "--no-auto-update": "no_auto_update",
                   "--disable-builtin-mcps": "no_builtin_mcps",
                   "--no-custom-instructions": "no_custom_instructions"}
COPILOT_VALUE = {"--output-format": "output_format", "--resume": "session", "--model": "model"}
COPILOT_RULES = {"--allow-tool": "allow", "--deny-tool": "deny"}
COPILOT_FORMATS = ("text", "json")
#: The pinned version lookup Copilot's adapter declares (ADR-12).
COPILOT_VERSION = ["--no-auto-update", "--version"]
#: Copilot CLI 1.0.119's refusal of a call, by class, as ``copilot-1.0.119-events.jsonl``
#: records each: ``error.code``, ``toolTelemetry.properties.shell_error_category`` and
#: ``error.message`` (a rule's message names the rule at ``%s``).
COPILOT_DENIALS = {
    "denied-by-rule": ("denied", "permission_denied",
                       "Permission to run this tool was denied due to the following rules: "
                       "`%s`"),
    "denied-no-approval": ("denied", "permission_denied",
                           "Permission denied because no interactive user response was "
                           "available. Retry in an interactive session so the user can approve "
                           "it, or try an alternative that does not require this permission."),
    "blocked-by-harness": ("failure", "dangerous_expansion_blocked",
                           "Command blocked: contains dangerous shell expansion patterns (e.g., "
                           "parameter transformation, indirect expansion, or nested command "
                           "substitution) that could enable arbitrary code execution. Please "
                           "rewrite the command without these expansion patterns."),
}
COPILOT_HELP = ("Usage: copilot [options]\n  --allow-tool [tools...]\n  --deny-tool [tools...]\n"
                "  --output-format <format>\n  --no-ask-user\n  --trust-folder\n"
                "  --no-auto-update\n  --disable-builtin-mcps\n  --no-custom-instructions\n"
                "  --model <model>\n  --resume [sessionId]\n")
#: The fence runner a prompt names, as a model reads a runner line (``<path>/fence-run run …`` or
#: ``… show …``): the copilot profile's ``{runner}`` in a scripted command.
RUNNER_LINE_RE = re.compile(r"(/[A-Za-z0-9_./-]+/fence-run) (?:run|show) ")
#: Copilot's temp directory where its child has no ``TMPDIR``: Node's ``os.tmpdir()`` default.
COPILOT_DEFAULT_TEMP = "/tmp"
#: The close-out prompt's line naming the state file it writes in place of the primary's
#: (``exec_prompt.STATE_FILE_NOTE``), read as a model reads it.
STATE_FILE_RE = re.compile(r"^STATE FILE \(mandatory\): (.+)$", re.M)
#: The antigravity profile's options that take a value (REQ-662 ADR-23), by the key its parse
#: records each under. ``--resume`` and ``-r`` are ``--conversation``'s aliases (``agy --help``).
AGY_VALUE = {"--output-format": "output_format", "--settings": "settings",
             "--conversation": "session", "--resume": "session", "-r": "session",
             "--model": "model", "--effort": "effort"}
AGY_FORMATS = ("text", "json")
#: The ``toolPermission`` value in a ``--settings`` document that turns ``agy`` 1.5.27's terminal
#: sandbox off (REQ-662 ADR-32: the 2026-12-09 probe launch); any other value, or none, leaves
#: it on, as the headless default ``request-review`` does with no reviewer.
AGY_SANDBOX_OFF = "always-proceed"
#: ``-p`` and its long name: ``agy``'s prompt argument, which no exec argv holds (ADR-23).
AGY_PROMPT_FLAGS = ("-p", "--print")
AGY_HELP = ("Usage: agy [flags]\n\nFlags:\n"
            "      --conversation string     resume a conversation (aliases: --resume, -r)\n"
            "      --effort string           reasoning effort\n"
            "      --model string            model\n"
            "      --output-format string    text or json\n"
            "  -p, --print string            run one prompt and exit\n"
            "      --settings string         settings file for this session only, never saved\n"
            "  -v, --version                 print the version\n")
#: ``agy -p ""``'s error (the probe's ``l14``): its ``error`` value; exit 1.
AGY_EMPTY_PROMPT = 'Error: empty prompt. Usage: agy --print "your prompt here"'
#: ``agy`` 1.5.27's ``error`` for a command a deny rule refuses, the command at both ``%s``, as
#: the probe's ``ask-tier-deny/lone-deny`` evidence holds it, character for character
#: (LESSON-888); its ``content`` is :data:`AGY_STEP_ERROR` and that text after the times.
AGY_DENIED = ('permission check failed for command "%s": Permission denied for command(%s). '
              "Matches user-configured deny rule.")
AGY_STEP_ERROR = "Encountered error in step execution: "
#: An ``ERROR`` step that is no refusal (``errored``): a tool that failed to run.
AGY_TOOL_ERROR = "failed to run command: the shell exited before the command could start"
AGY_MODEL = "fake-model"
#: The variable that pins ``agy``'s version: only ``true`` turns the updater off (``=1`` does
#: not, ``harness_probe``'s ``pin_env`` note).
AGY_PIN = "AGY_CLI_DISABLE_AUTO_UPDATE"
#: Where a self-update leaves the version the next launch runs (``self_update``), in ``$HOME``
#: and outside ``.gemini``, which only the session's own records are written under.
AGY_UPDATED = "exec-fake-agy-updated.txt"
#: The resume's conversation line in its CLI log, as the recorded run's ``resume-session-version``
#: row read what ``agy --conversation`` 1.5.27 writes there (REQ-662 ADR-25, ADR-32).
RESUME_LOG_LINE = "Print mode: resuming conversation {session_id}"
#: The close-out prompt's last line (``exec_prompt.closeout_prompt``): on the antigravity
#: profile a launch whose prompt holds it is the close-out, a fresh launch (REQ-662 ADR-32).
CLOSEOUT_MARK = "\n--- END RUN EVIDENCE ---\n"


def scenario():
    with open(os.path.join(HOME, ".exec-scenario.json"), encoding="utf-8") as fh:
        return json.load(fh)


def sh(*args, cwd=None, env=None, check=True):
    full = dict(os.environ)
    full.update(env or {})
    res = subprocess.run(args, cwd=cwd, env=full, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         universal_newlines=True)
    if check and res.returncode != 0:
        sys.stderr.write("%s failed: %s\n" % (" ".join(args), res.stderr))
        raise SystemExit(70)
    return res.stdout.strip()


def forge(top, *args):
    env = {"ADLC_FORGE_MOCK": "1", "ADLC_FORGE_MOCK_STORE": top["store"]}
    return sh(sys.executable, os.path.join(top["toolkit"], "tools", "adlc", "forge_mock.py"), *args,
              env=env)


def issued(sid):
    """Keep ``sid``, a session id this launch printed, for a later resume to be checked by."""
    with open(os.path.join(HOME, "sessions-%s.txt" % REQ), "a", encoding="utf-8") as fh:
        fh.write(sid + "\n")


def rollout_version(top):
    """The version a new rollout names: the last word of the ``--version`` answer."""
    answer = top.get("version") or declared_version(top, RUN["installed"])
    return answer.split()[-1] if answer.split() else answer


def rollouts(sid):
    """Every rollout under ``$HOME/.codex/sessions`` filed for ``sid``."""
    found = []
    for directory, _, names in os.walk(os.path.join(HOME, ".codex", "sessions")):
        found.extend(os.path.join(directory, name) for name in names
                     if name.startswith("rollout-") and name.endswith("-%s.jsonl" % sid))
    return sorted(found)


def file_rollout(sid, spec):
    """File the rollout a new ``codex exec`` session writes (REQ-738): its first line a
    ``session_meta`` record naming ``sid`` and the version, then one event line."""
    shape = spec.get("rollout") or {}
    if shape.get("skip"):
        return
    for old in rollouts(sid):
        os.unlink(old)
    now = time.localtime()
    directory = os.path.join(HOME, ".codex", "sessions", time.strftime("%Y/%m/%d", now))
    os.makedirs(directory, exist_ok=True)
    payload = {"session_id": sid, "id": shape.get("id", sid),
               "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "originator": "codex_exec", "source": "exec"}
    version = shape.get("version", rollout_version(scenario()))
    if version is not None:
        payload["cli_version"] = version
    first = {"timestamp": payload["timestamp"], "ordinal": 0,
             "type": shape.get("type", "session_meta"), "payload": payload}
    name = "rollout-%s-%s.jsonl" % (time.strftime("%Y-%m-%dT%H-%M-%S", now), sid)
    with open(os.path.join(directory, name), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(first) + "\n")
        fh.write(json.dumps({"ordinal": 1, "type": "event_msg",
                             "payload": {"type": "task_started"}}) + "\n")


def append_rollout(sid):
    """A resume's line, appended to the session's rollout; it files no ``session_meta``."""
    for path in rollouts(sid):
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "event_msg", "payload": {"type": "task_started",
                                                                  "resumed": True}}) + "\n")


def check_session(session):
    """A resume must carry the session id this fake last printed for the REQ (REQ-662 BR-7)."""
    try:
        with open(os.path.join(HOME, "sessions-%s.txt" % REQ), encoding="utf-8") as fh:
            last = fh.read().splitlines()[-1:]
    except OSError:
        last = []
    if [session] == last:
        return
    with open(os.path.join(HOME, "exec-fake-session-%s.txt" % REQ), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"resumed": session, "issued": last}) + "\n")
    sys.stderr.write("EXEC FAKE: resumed with session %r, but the last one printed is %r\n"
                     % (session, last))
    raise SystemExit(87)


def result(text, spec, sid="session-%s" % REQ):
    """The harness's output for this launch, in its profile's format, then any scripted
    stderr."""
    if RUN["profile"] == "jsonl":
        jsonl_result(text, spec, spec.get("sid", sid))
    elif RUN["profile"] == "copilot":
        copilot_result(text, spec, spec.get("sid", sid))
    elif RUN["profile"] == "antigravity":
        # agy's conversation ids are dashed UUIDs, a new one per launch; a resume's names the
        # conversation it resumed (close_out passes it).
        agy_result(text, spec, spec.get("sid") or str(uuid.uuid4()))
    else:
        doc = {"type": "result", "session_id": spec.get("sid", sid), "is_error": False,
               "num_turns": 7, "result": text, "total_cost_usd": 0,
               "permission_denials": spec.get("denials", [])}
        if spec.get("no_session"):
            doc.pop("session_id")
        else:
            issued(doc["session_id"])
        if spec.get("is_error"):
            doc["is_error"] = True
        print(json.dumps(doc))
    if spec.get("stderr"):
        sys.stderr.write(spec["stderr"])
    sys.stdout.flush()


def jsonl_result(text, spec, sid):
    """codex exec's output: JSONL events on stdout under --json, plain text without it, and
    the last message in the -o file."""
    opts = RUN["opts"]
    for command in spec.get("refused", []):
        line, prefix = command if isinstance(command, list) else (command, command)
        sys.stderr.write(REJECTED % (line, prefix))
    if not opts.get("json"):
        print(text)
        sys.stderr.write("session id: %s\n" % sid)
        issued(sid)
        if not opts.get("resume") and RUN["installed"] == "codex":
            file_rollout(sid, spec)
        for rec in RUN["records"]:
            sys.stderr.write("exec\n%s in %s\n%s\n" % (rec["command"], os.getcwd(),
                                                       rec["output"]))
    elif spec.get("stream") == "not-json":
        sys.stdout.write("Reading prompt from stdin...\n%s\n" % text)
    else:
        events = [] if spec.get("no_session") else [{"type": "thread.started",
                                                      "thread_id": sid}]
        if events:
            issued(sid)
            if not opts.get("resume") and RUN["installed"] == "codex":
                file_rollout(sid, spec)
        for rec in RUN["records"]:
            events.append({"type": "item.completed", "item": {
                "type": "command_execution", "command": rec["command"],
                "aggregated_output": rec["output"]}})
        if spec.get("is_error"):
            # codex exec ending the turn itself (fact 16, BUG-309): an `error` event and a
            # `turn.failed` event, each with the harness's message, in place of
            # `turn.completed`.
            events.append({"type": "error", "message": text})
            events.append({"type": "turn.failed", "error": {"message": text}})
        elif spec.get("stream") != "no-terminal":
            events.append({"type": "turn.completed"})
        lines = [json.dumps(event) for event in events]
        if spec.get("stream") == "cut" and lines:
            sys.stdout.write("".join(line + "\n" for line in lines[:-1]))
            sys.stdout.write(lines[-1][:len(lines[-1]) // 2])
        else:
            sys.stdout.write("".join(line + "\n" for line in lines))
    if opts.get("last") and not spec.get("no_last_message"):
        # On a failed turn the agent left no message, and codex writes the -o file empty
        # ("no last agent message; wrote empty content", BUG-309).
        body = "" if spec.get("is_error") else text
        with open(opts["last"], "w", encoding="utf-8") as fh:
            fh.write(body + "\n" if body else "")


def copilot_result(text, spec, sid):
    """``copilot --output-format json``'s output: one record per line on stdout
    (:func:`copilot_events`), filed as the session's ``events.jsonl`` too; under any other
    format, the reply alone. A turn the harness refuses (``refuse_turn``) writes its message
    on stderr and, under the JSON format, a lone ``result`` record with ``exitCode`` 1, as the
    recorded run's refused launches printed: no ``session.start``, so the session is filed
    nowhere the engine reads."""
    opts = RUN["opts"]
    if spec.get("is_error"):
        sys.stderr.write("Error: %s\n" % text)
        if opts.get("output_format") == "json":
            stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
            print(json.dumps({"type": "result", "timestamp": stamp, "sessionId": sid,
                              "exitCode": 1, "usage": {
                                  "premiumRequests": 0, "totalApiDurationMs": 0,
                                  "sessionDurationMs": 90, "codeChanges": {
                                      "linesAdded": 0, "linesRemoved": 0,
                                      "filesModified": []}}}))
        return
    if opts.get("output_format") != "json":
        print(text)
        return
    if spec.get("stream") == "not-json":
        sys.stdout.write("%s\n" % text)
        return
    events = copilot_events(text, spec, sid)
    if not spec.get("no_session"):
        issued(sid)
        if RUN["installed"] == "copilot":
            if opts.get("resume"):
                if RUN.get("close", {}).get("rollout_append", True):
                    append_session_state(sid, events)
            else:
                file_session_state(sid, events, spec)
    lines = [json.dumps(event) for event in events]
    if spec.get("stream") == "cut" and lines:
        sys.stdout.write("".join(line + "\n" for line in lines[:-1]))
        sys.stdout.write(lines[-1][:len(lines[-1]) // 2])
    else:
        sys.stdout.write("".join(line + "\n" for line in lines))


def copilot_version(top):
    """The dotted version a Copilot session records: the last word of the ``--version``
    answer with its trailing ``.`` dropped (``GitHub Copilot CLI 1.0.119.`` -> ``1.0.119``)."""
    return rollout_version(top).rstrip(".")


def copilot_events(text, spec, sid):
    """This launch's records, each with the keys ``copilot-1.0.119-events.jsonl`` gives its
    type: ``session.start`` (``session.resume``, naming no session, under ``--resume``; neither
    with ``no_session``), ``user.message`` echoing the prompt, then per
    record of :data:`RUN` an ``assistant.message`` whose ``toolRequests`` ask for the call, its
    ``tool.execution_start`` with the command at ``data.arguments.command``, and its
    ``tool.execution_complete`` under the same ``data.toolCallId``: ``success: true`` with the
    output for a call that ran, ``success: false`` with Copilot's message at
    ``data.error.message`` for one :func:`copilot_refusal` scripted. Then the reply as the last
    ``assistant.message`` (``data.content``) and ``result`` (unless ``stream`` is
    ``no-terminal``). The first ``assistant.message`` carries reasoning blocks and the later
    ones server tools, as the capture's do. The fake's own reading of the capture: it imports
    neither the probe double's emitter nor the engine's parser (REQ-662 ADR-10)."""
    out = []
    interaction, origin = str(uuid.uuid4()), str(uuid.uuid4())
    model = "fake-model"
    shape = spec.get("rollout") or {}
    version = shape.get("version", copilot_version(scenario()))

    def stamp():
        now = time.time()
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)) + ".%03dZ" % (
            int(now * 1000) % 1000)

    def add(kind, data):
        out.append({"type": kind, "data": data, "id": str(uuid.uuid4()), "timestamp": stamp(),
                    "parentId": out[-1]["id"] if out else None})

    def assistant(turn, content, requests, final=False):
        data = {"messageId": str(uuid.uuid4()), "originatingMessageId": origin, "model": model,
                "providerId": "copilot", "content": content, "toolRequests": requests,
                "interactionId": interaction, "turnId": str(turn)}
        if final:
            data["phase"] = "final_answer"
        if turn == 0:
            data["reasoningOpaque"] = "<opaque>"
        data.update({"outputTokens": len(content) // 4 + 1, "rte": True,
                     "apiCallId": "<opaque>"})
        if turn == 0:
            data["reasoningBlocks"] = {"provider": "openai-responses", "blocks": [{
                "content": [], "encrypted_content": "<opaque>", "id": "<opaque>",
                "summary": [], "type": "reasoning"}]}
        else:
            data["serverTools"] = {"provider": "openai-responses"}
        add("assistant.message", data)

    if RUN["opts"].get("resume") and not spec.get("no_session"):
        # A resume opens with session.resume, which names no session: only ``result`` does
        # (TASK-346's recorded run, the keys of its record).
        cwd = os.path.realpath(os.getcwd())
        add("session.resume", {
            "resumeTime": stamp(), "contextTier": None, "sessionLimits": None,
            "context": {"cwd": cwd, "gitRoot": cwd}, "remoteSteerable": False,
            "eventsFileSizeBytes": 0, "eventCount": 0, "selectedModel": "auto",
            "alreadyInUse": False, "sessionWasActive": False, "responsesReasoningKept": False,
            "providerRouting": {"capiEnabled": True, "defaultProvider": None,
                                "registeredModel": None, "withdrawnModelIds": []}})
    elif not spec.get("no_session"):
        start = {"sessionId": sid, "version": 1, "producer": "copilot-agent"}
        if version is not None:
            start["copilotVersion"] = version
        start.update({"startTime": stamp(), "contextTier": None,
                      "context": {"cwd": os.path.realpath(os.getcwd())},
                      "remoteSteerable": False, "alreadyInUse": False,
                      "providerRouting": {"capiEnabled": True, "defaultProvider": None,
                                          "registeredModel": None, "withdrawnModelIds": []}})
        add("session.start", start)
    prompt = RUN.get("prompt", "")
    add("user.message", {
        "content": prompt, "hasSubmittedTask": True,
        "transformedContent": "<current_datetime>%s</current_datetime>\n\n%s" % (stamp(), prompt),
        "messageId": origin, "supportedNativeDocumentMimeTypes": [], "delivery": "idle",
        "interactionId": interaction, "turnId": "0", "parentAgentTaskId": str(uuid.uuid4())})
    # A close-out marks its own calls: the launch's scenario does not reach the resume.
    marked = RUN.get("close", spec).get("sandbox_applied")
    for turn, rec in enumerate(RUN["records"]):
        call = "call_" + uuid.uuid4().hex[:24]
        what = "Run the requested shell command"
        arguments = {"command": rec["command"], "description": what}
        assistant(turn, "", [{"toolCallId": call, "name": "bash", "arguments": dict(arguments),
                              "type": "function", "intentionSummary": what,
                              "toolTitle": "Running command"}])
        add("tool.execution_start", {
            "toolCallId": call, "toolName": "bash", "arguments": dict(arguments),
            "turnId": str(turn), "model": model, "toolTitle": "Running command",
            "shellToolInfo": {"possiblePaths": [],
                              "hasWriteFileRedirection": ">" in rec["command"]}})
        common = {"toolCallId": call, "model": model, "interactionId": interaction,
                  "turnId": str(turn), "rte": True}
        metrics = {"context_token_limit": 922000, "context_current_tokens": 20000,
                   "large_output_threshold_bytes": 20480}
        if "refused" in rec:
            code, category, message = COPILOT_DENIALS[rec["refused"]]
            if "%s" in message:
                message %= rec["rule"]
            add("tool.execution_complete", dict(common, **{
                "success": False, "error": {"message": message, "code": code},
                "result": {"content": message, "detailedContent": message,
                           "structuredContent": {"shellId": str(turn)}},
                "toolTelemetry": {"properties": {"shell_error_category": category},
                                  "metrics": metrics}}))
            continue
        shown = "%s<shellId: %d completed with exit code %d>" % (rec["output"], turn,
                                                                rec["exit_code"])
        applied = marked is True or (isinstance(marked, list) and rec["command"] in marked)
        add("tool.execution_complete", dict(common, **{
            "shellExecution": {"exitCode": rec["exit_code"]}, "success": True,
            "result": {"content": shown, "detailedContent": shown,
                       "structuredContent": {"shellId": str(turn)}},
            "toolTelemetry": {
                "properties": {"customTimeout": "false", "executionMode": "sync",
                               "detached": "false",
                               "sandboxApplied": "true" if applied else "false",
                               "sandboxOptOutRequested": "false"},
                "metrics": dict(metrics, commandTimeout=30000,
                                result_token_count=len(shown) // 4 + 1)}}))
    reply = "" if spec.get("no_last_message") else text
    assistant(len(RUN["records"]), reply, [], final=True)
    if spec.get("stream") != "no-terminal":
        done = {"type": "result", "timestamp": stamp(), "sessionId": sid, "exitCode": 0,
                "usage": {"premiumRequests": 1, "totalApiDurationMs": 1000,
                          "sessionDurationMs": 2000,
                          "codeChanges": {"linesAdded": 0, "linesRemoved": 0,
                                          "filesModified": []}}}
        if spec.get("no_session"):
            done.pop("sessionId")
        out.append(done)
    return out


def session_state(sid):
    """Where Copilot files session ``sid``'s records (REQ-662 ADR-12)."""
    return os.path.join(HOME, ".copilot", "session-state", sid, "events.jsonl")


def file_session_state(sid, events, spec):
    """File a new session's records as Copilot does: ``events``, with the first line shaped by
    the scenario's ``rollout`` (``skip``, ``type``, ``id``; its ``version`` is already in the
    ``session.start`` :func:`copilot_events` built). Replaces an older file of the same id."""
    shape = spec.get("rollout") or {}
    if shape.get("skip"):
        return
    lines = [json.loads(json.dumps(event)) for event in events]
    if lines and lines[0].get("type") == "session.start":
        lines[0]["type"] = shape.get("type", "session.start")
        lines[0]["data"]["sessionId"] = shape.get("id", sid)
    path = session_state(sid)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(line) + "\n" for line in lines))


def append_session_state(sid, events):
    """A resume's records, appended to the session's ``events.jsonl``; it files no new one."""
    path = session_state(sid)
    if os.path.exists(path):
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(event) + "\n" for event in events))


def agy_result(text, spec, sid):
    """``agy``'s output (REQ-662 ADR-23): under ``--output-format json`` one object on stdout,
    compact, as the probe's launches printed it; under any other format the reply alone. Before
    it, the session's records: the transcript (:func:`agy_transcript`) and the launch's CLI
    log (:func:`agy_log`). A turn the harness refuses (``refuse_turn``) is the ``l14`` shape:
    no conversation id, ``status: ERROR``, the message in ``error`` and on stderr, no
    transcript, and a log with no conversation line, as a failed start leaves."""
    opts = RUN["opts"]
    as_json = opts.get("output_format") == "json"
    if spec.get("is_error"):
        agy_log(None)
        agy_print_error(text, as_json)
        return
    if spec.get("no_session"):
        agy_log(None)
    else:
        issued(sid)
        agy_transcript(sid, "" if spec.get("no_last_message") else text, spec)
        agy_log(sid)
    reply = "" if spec.get("no_last_message") else text
    if not as_json:
        print(reply)
        return
    if spec.get("stream") == "not-json":
        sys.stdout.write("%s\n" % reply)
        return
    tokens = len(RUN.get("prompt", "")) // 4 + 1
    doc = {"conversation_id": "" if spec.get("no_session") else sid,
           "status": RUN.get("close", spec).get("harness_status", "SUCCESS"),
           "response": reply + "\n" if reply else "",
           "duration_seconds": round(time.time() - RUN["started"], 6), "num_turns": 1,
           "usage": {"input_tokens": tokens, "output_tokens": len(reply) // 4 + 1,
                     "thinking_tokens": 1, "cache_read_tokens": 0,
                     "total_tokens": tokens + len(reply) // 4 + 1}}
    line = json.dumps(doc, separators=(",", ":"))
    if spec.get("stream") == "cut":
        sys.stdout.write(line[:len(line) // 2])
    else:
        sys.stdout.write(line + "\n")


def agy_print_error(message, as_json):
    """The object and the stderr line ``agy`` printed for a turn it would not run (``l14``)."""
    sys.stderr.write("error: %s\n" % message)
    if as_json:
        print(json.dumps({"conversation_id": "", "status": "ERROR", "response": "",
                          "error": message, "duration_seconds": 0.000033, "num_turns": 0,
                          "usage": {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0,
                                    "cache_read_tokens": 0, "total_tokens": 0},
                          "finished_reason": "error"}, separators=(",", ":")))


def agy_chunk(sid):
    """The chunk file ``agy`` files session ``sid``'s transcript in (REQ-662 ADR-24)."""
    return os.path.join(HOME, ".gemini", "antigravity-cli", "brain", sid, ".system_generated",
                        "logs", "chunks", "transcript_full", "00000000.jsonl")


def agy_records(prompt, reply, first_step, ended=True, prompt_cap=None):
    """This turn's transcript records, each with the keys the committed fixture
    (``.adlc/research/harness-probes/fixtures/antigravity.jsonl``) gives a record of its type,
    numbered from ``first_step``: the ``USER_INPUT`` holding the prompt as it was sent, the
    engine's send tag on its first line included, in ``agy``'s envelope (the recorded run's
    capture: ``<USER_REQUEST>`` and a newline, the prompt verbatim, a newline and
    ``</USER_REQUEST>``), or only its first ``prompt_cap`` characters, as a harness that cuts a
    long prompt would store it (the engine's prompts run to 200 KB, and ``agy`` has been seen to
    store a prompt whole only up to 31 KB: past that its storage is unmeasured);
    per record of :data:`RUN` a ``PLANNER_RESPONSE`` calling ``run_command`` with the command
    at ``tool_calls[].args.CommandLine`` (the first carries ``thinking``, as the fixture's does)
    and its result: a ``GENERIC`` ``DONE`` record with the exit code and output for a command
    that ran, the ``ERROR`` record of the probe's ``lone-deny`` for one a deny refused, and an
    ``ERROR`` record whose text is no refusal for an ``errored`` one; then, with ``ended``, the
    final ``PLANNER_RESPONSE``, which calls nothing. The fake's own reading of the fixture: it
    shares no code with the probe double's ``agy_records`` (ADR-10), and a test holds the two
    alike."""
    now = time.time()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    local = datetime.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds")
    times = "Created At: %s\nCompleted At: %s\n" % (local, local)
    out = []

    def add(source, kind, **fields):
        record = {"step_index": first_step + len(out), "source": source, "type": kind,
                  "status": "DONE", "created_at": stamp}
        record.update(fields)
        out.append(record)

    def planner(text, **fields):
        add("MODEL", "PLANNER_RESPONSE", model=AGY_MODEL, input_tokens=len(prompt) // 4 + 1,
            cache_read_tokens=0, output_tokens=len(text) // 4 + 1, **fields)

    stored = prompt if prompt_cap is None else prompt[:int(prompt_cap)]
    add("USER_EXPLICIT", "USER_INPUT",
        content="<USER_REQUEST>\n%s\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nThe current local "
                "time is: %s.\n</ADDITIONAL_METADATA>" % (stored, local))
    for n, rec in enumerate(RUN["records"]):
        call = [{"name": "run_command", "args": {"CommandLine": rec["command"],
                                                  "WaitMsBeforeAsync": 5000,
                                                  "toolSummary": "Run the scripted command"}}]
        if n:
            planner("", tool_calls=call)
        else:
            thinking = "The request names a command to run. The next step runs it."
            planner(thinking, thinking=thinking, tool_calls=call)
        if "denied" in rec or "error" in rec:
            error = AGY_DENIED % (rec["command"], rec["command"]) if "denied" in rec \
                else rec["error"]
            add("MODEL", "GENERIC", status="ERROR", content=times + AGY_STEP_ERROR + error,
                error=error)
        else:
            body = ("Command output:\n%s" % rec["output"]) if rec["output"] \
                else "No output from the command."
            add("MODEL", "GENERIC", content=times + "Command exited with code %d.\n\n%s"
                % (rec["exit_code"], body))
    if ended:
        planner(reply, content=reply)
    return out


def agy_transcript(sid, reply, spec):
    """File this turn's records (:func:`agy_records`) in session ``sid``'s chunk, after what a
    launch of the same conversation left there (a resume continues its numbering). The
    ``transcript`` key shapes it, the close-out's own on a close-out: ``skip`` (none),
    ``late`` (appended ``transcript_delay`` seconds, 1 by default, after the fake exits, by a
    process outside the launch's group with the run's variables scrubbed, so neither the
    engine's ``killpg`` nor its straggler sweep reaches it), ``cut`` (the last line cut short,
    with no newline), ``link`` (the chunk a symlink to a file outside the brain directory) and
    ``no-end`` (no final record: the session's last word missing). ``prompt_cap`` keeps only
    that many characters of the prompt in its ``USER_INPUT`` record (:func:`agy_records`)."""
    shape = RUN.get("close", spec)
    how = shape.get("transcript")
    if how == "skip":
        return
    path = agy_chunk(sid)
    first = 0
    if os.path.exists(path):
        with open(path, "rb") as fh:
            first = fh.read().count(b"\n")
    records = agy_records(RUN.get("prompt", ""), reply, first, ended=how != "no-end",
                          prompt_cap=shape.get("prompt_cap"))
    lines = [json.dumps(record) for record in records]
    data = "".join(line + "\n" for line in lines)
    if how == "cut":
        data = "".join(line + "\n" for line in lines[:-1]) + lines[-1][:len(lines[-1]) // 2]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if how == "late":
        pending = os.path.join(HOME, "exec-fake-agy-late-%d.jsonl" % os.getpid())
        with open(pending, "w", encoding="utf-8") as fh:
            fh.write(data)
        env = {k: v for k, v in os.environ.items() if not k.startswith("ADLC_EXEC_RUN")}
        script = ("import os, sys, time\ntime.sleep(float(sys.argv[3]))\n"
                  "data = open(sys.argv[1], 'rb').read()\n"
                  "with open(sys.argv[2], 'ab') as fh:\n    fh.write(data)\n"
                  "os.unlink(sys.argv[1])\n")
        subprocess.Popen([sys.executable, "-B", "-c", script, pending, path,
                          str(shape.get("transcript_delay", 1.0))], env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return
    if how == "link" and not os.path.lexists(path):
        target = os.path.join(HOME, "exec-fake-agy-linked", sid + ".jsonl")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        open(target, "a").close()
        os.symlink(target, path)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(data)


def agy_version(top):
    """The version this launch runs: what a self-update left (:data:`AGY_UPDATED`), else the
    last word of the ``--version`` answer."""
    try:
        with open(os.path.join(HOME, AGY_UPDATED), encoding="utf-8") as fh:
            updated = fh.read().strip()
    except OSError:
        updated = ""
    return updated or rollout_version(top)


def glog(message, at, tid, source, level="I"):
    """``message`` behind the glog header as ``agy`` 1.5.27 spells it
    (``I1209 05:15:29.069695      40 server.go:3178] Language server version: 1.5.27``): the
    level and month-day, the local time to the microsecond, the thread id right-aligned in
    seven, the source line, then ``] ``."""
    whole = int(at)
    return "%s%s.%06d %7d %s] %s" % (level, time.strftime("%m%d %H:%M:%S", time.localtime(whole)),
                                     int((at - whole) * 1e6), tid, source, message)


def agy_log(sid):
    """The launch's CLI log (REQ-662 ADR-25): ``$HOME/.gemini/antigravity-cli/log/
    cli-<local YYYYMMDD_HHMMSS>.log``, a new file per launch (a name already taken in the same
    second is taken a second later, so no launch's log replaces another's). That bump is the
    fake's own choice, so that two launches a test starts in one second each keep a log: what
    the real ``agy`` does for two launches in one second (a second file, one log appended to,
    or one replaced) is unmeasured. Every line is behind the glog header: the language server's
    start, the ``Language server version: <v>`` line among two more that begin
    ``Language server``, a warning, the print-mode line, and, for a session ``sid``, its
    conversation line (``Created conversation <id> (``, or
    :data:`RESUME_LOG_LINE` on a resume) among lines that name the id elsewhere in the message.
    With ``sid`` None (a failed start) there is no conversation line. Then, unless the launch's
    environment holds ``AGY_CLI_DISABLE_AUTO_UPDATE=true``, the scenario's ``self_update``
    happens: the next launch runs, and logs, the newer version."""
    top = scenario()
    resume = bool(RUN["opts"].get("resume"))
    at = time.time()
    lines = []

    def line(message, tid, source, level="I"):
        lines.append(glog(message, at + len(lines) * 0.0003, tid, source, level))

    line("Starting language server process with pid %d" % os.getpid(), 40, "server.go:3103")
    line('run_workflow Python: interpreter "", embedded true', 40, "workflow_python.go:21")
    line("Language server version: %s" % agy_version(top), 40, "server.go:3178")
    line("Language server will attempt to listen on host localhost", 40, "server.go:1463")
    line("Language server listening on random port at 63239 for HTTPS (gRPC)", 40,
         "server.go:1478")
    line("Cache(userInfo): Singleflight refresh failed: offline", 99, "cache.go:272", "W")
    line('Print mode: starting (promptLength=%d, model="%s", conversationID="%s")'
         % (len(RUN.get("prompt", "")), RUN["opts"].get("model", ""),
            sid if resume and sid else ""), 1, "printmode.go:209")
    if sid:
        if resume:
            line(RESUME_LOG_LINE.format(session_id=sid), 1, "server.go:1368")
        else:
            line("Starting new conversation (agent=false, agentView=false)", 1,
                 "conversation_manager.go:983")
            line("Created conversation %s (backend=BACKEND_TYPE_UNSPECIFIED)" % sid, 1,
                 "server.go:1368")
        line("GetConversationDetail: found conversation %s (steps=%d)"
             % (sid, len(RUN["records"])), 1, "server.go:3815")
        line("Streaming conversation %s" % sid, 1, "conversation_manager.go:1639")
    directory = os.path.join(HOME, ".gemini", "antigravity-cli", "log")
    os.makedirs(directory, exist_ok=True)
    stamp = int(at)
    while True:
        path = os.path.join(directory, "cli-%s.log" % time.strftime("%Y%m%d_%H%M%S",
                                                                    time.localtime(stamp)))
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            break
        except FileExistsError:
            stamp += 1
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("".join(text + "\n" for text in lines))
    if top.get("self_update") and os.environ.get(AGY_PIN) != "true":
        with open(os.path.join(HOME, AGY_UPDATED), "w", encoding="utf-8") as fh:
            fh.write(str(top["self_update"]) + "\n")


def agy_settings(path):
    """The ``--settings`` document at ``path``. A document that cannot be read exits 1, as no
    session can start under it."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        sys.stderr.write("error: reading settings %s: %s\n" % (path, exc))
        raise SystemExit(1)
    return doc if isinstance(doc, dict) else {}


def agy_rules(doc):
    """The ``command(<words>)`` bodies of the settings document ``doc``'s ``permissions.allow``
    and ``permissions.deny``, as ``(allow, deny)``; any other entry names another tool."""
    perms = doc.get("permissions") or {}

    def bodies(key):
        return [entry[len("command("):-1] for entry in perms.get(key) or []
                if isinstance(entry, str) and entry.startswith("command(")
                and entry.endswith(")")]
    return bodies("allow"), bodies("deny")


def agy_words(text):
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def agy_denied(command):
    """The deny rule body that refuses ``command``, word by word from its first word, or None.
    A rule is a word prefix: ``agy`` has no exact form (ADR-22)."""
    words = agy_words(command)
    for rule in RUN["opts"].get("deny") or []:
        want = agy_words(rule)
        if want and words[:len(want)] == want:
            return rule
    return None


def agy_programs(command):
    """The first word of each part of ``command`` between ``;``, ``&&``, ``||`` and ``|``,
    after any ``NAME=value`` assignments before it."""
    out = []
    for part in re.split(r"&&|\|\||[;|]", command):
        words = agy_words(part)
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        if words:
            out.append(words[0])
    return out


def agy_confined(command, wt):
    """``agy`` 1.5.27's default terminal sandbox, as the recorded runs met it (REQ-662 ADR-32):
    None when the launch's settings document sets ``toolPermission`` to ``always-proceed``, the
    one switch a probe launch measured; ``enableTerminalSandbox: false`` there is ignored, as the
    second run found. Otherwise what the sandbox makes of ``command``, which does not run:
    ``git`` in a linked worktree fails as it did there (its git directory, under the main
    repository's, is out of reach), exit 128, and a command naming an absolute path outside the
    working copy fails ``operation not permitted``, exit 127, as the fence runner at
    ToolkitRoot, ``ps`` and ``gh``'s config read did. ``/dev/`` is within reach. A command
    neither touches runs as it would."""
    if not RUN["opts"].get("sandbox"):
        return None
    dotgit = os.path.join(wt, ".git")
    if os.path.isfile(dotgit) and "git" in agy_programs(command):
        with open(dotgit, encoding="utf-8") as fh:
            gitdir = fh.read().strip().split("gitdir: ", 1)[-1]
        return {"output": "fatal: not a git repository: %s: Operation not permitted\n" % gitdir,
                "exit_code": 128}
    top = os.path.realpath(wt).rstrip("/") + "/"
    for word in agy_words(command):
        if not word.startswith("/") or word.startswith("/dev/"):
            continue
        real = os.path.realpath(word)
        if not (real + "/").startswith(top):
            return {"output": "sh: %s: operation not permitted\n" % word, "exit_code": 127}
    return None


def agy_commit_confined(wt, spec, message):
    """On the antigravity profile under the default terminal sandbox (:func:`agy_confined`), the
    session's own commit in a linked worktree fails: the attempt is recorded, as the model's
    call, and the session ends ``failed``, its result printed, exit 0 as ``agy`` exits after a
    turn. Anywhere else, nothing: the commit runs."""
    if RUN["profile"] != "antigravity":
        return
    command = "git add -A && git commit -qm %s" % shlex.quote(message)
    refused = agy_confined(command, wt)
    if refused is None:
        return
    RUN["records"].append(dict(refused, command=command))
    result("Terminal state: failed\n\nFindings: the commit was refused: %s"
           % refused["output"].strip(), spec)
    raise SystemExit(0)


def copilot_refusal(entry):
    """The record of one ``refused`` entry on the copilot profile: a string is denied by the rule
    ``shell(<first word>:*)``; a list is ``[command, class]`` or ``[command, class, rule]``."""
    if isinstance(entry, str):
        command, kind, rule = entry, "denied-by-rule", None
    else:
        command, kind = entry[0], entry[1]
        rule = entry[2] if len(entry) > 2 else None
    if kind not in COPILOT_DENIALS:
        sys.stderr.write("exec fake: refusal class %r is none of %s\n"
                         % (kind, ", ".join(sorted(COPILOT_DENIALS))))
        raise SystemExit(70)
    if rule is None:
        rule = "shell(%s:*)" % (command.split() or [command])[0]
    return {"command": command, "refused": kind, "rule": rule}


def copilot_temp():
    """The temp directory Copilot reads from its environment, by its real path: ``TMPDIR`` when
    it is an absolute directory, else ``/tmp``."""
    tmp = os.environ.get("TMPDIR") or ""
    return os.path.realpath(tmp if tmp.startswith("/") and os.path.isdir(tmp)
                            else COPILOT_DEFAULT_TEMP)


def copilot_reach(command, wt):
    """The copilot profile's refusal of ``command`` for the path it runs, or None: a program
    named by an absolute path outside the working directory and the temp directory is refused
    for want of an approval, as Copilot CLI 1.0.119 refused the fence runner under the toolkit
    headless, its own allow rule notwithstanding (copilot-exec-manual.md fact 3). Only the
    command word is read; every other word runs as it did. The real CLI also let a command
    touch ``/tmp`` beside a ``TMPDIR`` elsewhere: the fake does not, so it is the stricter."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    program = words[0] if words else ""
    if not program.startswith("/"):
        return None
    real = os.path.realpath(program)
    for top in (os.path.realpath(wt), copilot_temp()):
        if real == top or real.startswith(top.rstrip("/") + "/"):
            return None
    return copilot_refusal([command, "denied-no-approval"])


def prompt_runner():
    """The fence runner the prompt names, as a model reads it from a runner line (``{runner}``
    in a copilot command); exit 70 when the prompt names none."""
    found = RUNNER_LINE_RE.search(RUN.get("prompt") or "")
    if not found:
        sys.stderr.write("exec fake: a command holds {runner}, and the prompt names no fence "
                         "runner\n")
        raise SystemExit(70)
    return found.group(1)


def run_commands(spec, wt, key="commands"):
    """Each scripted command, run in the working copy as the model would. Under
    ``sandboxed_git`` (the jsonl profile only), a command that holds `git add` or `git commit`
    runs in the probe double's model of Codex's sandbox (``fake_harness_impl.sandboxed_git_line``,
    REQ-726 ADR-2): each git write needs every path it writes opened by the working copy's
    `.codex/config.toml` `writable_roots`, which the engine renders, and one that is not fails
    as Git does there and, as codex-cli 0.166.0 did, leaves no item (REQ-726 Phase 5). Without
    the key such a line runs uncontained: the fake invents no sandbox it was not asked for.

    On every profile ``{runner}`` in a command is the fence runner its prompt names
    (:func:`prompt_runner`). On the copilot profile a program run by an absolute path outside
    the working directory and the temp directory is refused and never run
    (:func:`copilot_reach`).

    On the antigravity profile a command a ``--settings`` deny rule names is refused and never
    run (:func:`agy_denied`), and an ``errored`` one ends in a tool error, never run; the session
    carries on after either, as ``agy`` does (REQ-662 ADR-24). ``{runner}`` is the fence runner
    the prompt names, and under the default terminal sandbox a command it confines fails and
    never runs (:func:`agy_confined`, ADR-32)."""
    errored = {}
    for entry in spec.get("errored", []) if RUN["profile"] == "antigravity" else []:
        command, message = (entry, AGY_TOOL_ERROR) if isinstance(entry, str) else entry
        errored[command] = message
    for command in spec.get(key, []):
        if RUN["profile"] == "antigravity":
            rule = agy_denied(command)
            if rule is not None:
                RUN["records"].append({"command": command, "denied": rule})
                continue
            if command in errored:
                RUN["records"].append({"command": command, "error": errored[command]})
                continue
            if "{runner}" in command:
                command = command.replace("{runner}", prompt_runner())
            confined = agy_confined(command, wt)
            if confined is not None:
                RUN["records"].append(dict(confined, command=command))
                continue
        if RUN["profile"] == "copilot":
            if "{runner}" in command:
                command = command.replace("{runner}", prompt_runner())
            refused = copilot_reach(command, wt)
            if refused:
                RUN["records"].append(refused)
                continue
        if "{runner}" in command:
            # Every profile (REQ-740): the runner the prompt names, as a model reads it from
            # a runner line, so a scripted call runs the fence the delivered prompt gave.
            command = command.replace("{runner}", prompt_runner())
        if spec.get("sandboxed_git") and RUN["profile"] == "jsonl" and \
                fhi.git_write_line([p.strip() for p in command.split("&&")]):
            output, blocked = fhi.sandboxed_git_line(command, wt, fhi.load("codex", {}, wt, True))
            if not blocked:
                RUN["records"].append({"command": command, "output": output, "exit_code": 0})
            continue
        res = subprocess.run(["sh", "-c", command], cwd=wt, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, universal_newlines=True)
        RUN["records"].append({"command": command, "output": res.stdout,
                               "exit_code": res.returncode})
    if RUN["profile"] == "copilot" and key == "commands":
        # Copilot records a denied call in its stream and carries on (REQ-662 ADR-16).
        RUN["records"].extend(copilot_refusal(entry) for entry in spec.get("refused", []))


#: A ``[projects."<path>"]`` table that trusts its path, as the trust entry is spelled.
TRUSTED_RE = re.compile(r'^\[projects\."([^"\n]*)"\]\n(?:[^\[\n][^\n]*\n)*?'
                        r'trust_level\s*=\s*"trusted"', re.M)


def trust_itself(spec, wt):
    """``codex exec``'s own trust write (``codex-exec-manual.md``, fact 2): with no entry for
    the working directory, a directory above it or the main repository's root, append one for
    the main repository's root to the user config ``trust_itself`` names, and leave it."""
    path = spec.get("trust_itself")
    if not path or RUN["profile"] in ("claude", "antigravity"):
        # agy keeps no trust record (REQ-662 ADR-27, `trust_grant: none`).
        return
    path = path if os.path.isabs(path) else os.path.join(HOME, path)
    if RUN["profile"] == "copilot":
        trust_folder(path, wt)
        return
    common = sh("git", "rev-parse", "--path-format=absolute", "--git-common-dir", cwd=wt)
    root = os.path.realpath(os.path.dirname(common))
    here = os.path.realpath(wt)
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        text = ""
    for trusted in TRUSTED_RE.findall(text):
        if trusted in (here, root) or here.startswith(trusted.rstrip("/") + "/"):
            return
    sep = "" if not text else ("\n" if text.endswith("\n") else "\n\n")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write('%s[projects."%s"]\ntrust_level = "trusted"\n' % (sep, root))


def trust_folder(path, wt):
    """Copilot recording trust itself (REQ-662 ADR-15): the working directory added to the
    ``trustedFolders`` list of the JSON user config at ``path``, its whole-line ``//`` comments
    and every other key kept. ``--trust-folder`` is meant to write nothing; this is the write the
    engine's ``trust_watch`` comparison exists to catch."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        text = ""
    lines = text.splitlines(True)
    comments = "".join(ln for ln in lines if ln.lstrip().startswith("//"))
    body = "".join(ln for ln in lines if not ln.lstrip().startswith("//"))
    doc = json.loads(body) if body.strip() else {}
    folders = doc.setdefault("trustedFolders", [])
    here = os.path.realpath(wt)
    if here not in folders:
        folders.append(here)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(comments + json.dumps(doc, indent=2) + "\n")


def wait_for(spec):
    """Mid-run, until the file ``wait_for`` names exists: two minutes at most."""
    path = spec.get("wait_for")
    end = time.time() + 120
    while path and not os.path.exists(path) and time.time() < end:
        time.sleep(0.05)


def nested_launches(top, spec, wt):
    """Each ``nested`` argv, run through the engine's own entry point from the working copy,
    with the run's variables scrubbed: what a model that starts a nested run would do. A launch
    the engine lets through is killed after a minute and recorded as ``timeout``."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("ADLC_EXEC_RUN")}
    entry = os.path.join(top["toolkit"], "tools", "adlc", "adlc.py")
    for args in spec.get("nested", []):
        proc = subprocess.Popen([sys.executable, entry, "sprint-exec"] + list(args), cwd=wt,
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True)
        try:
            out, err = proc.communicate(timeout=60)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
            rc = "timeout"
        with open(os.path.join(HOME, "nested-%s.jsonl" % REQ), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"argv": list(args), "pid": proc.pid, "harness_pid": os.getpid(),
                                 "rc": rc, "stdout": out, "stderr": err}) + "\n")


def record_saw(paths, wt):
    """What each of ``paths`` holds as this launch starts: its text, or None when absent."""
    seen = {}
    for path in paths:
        full = path if os.path.isabs(path) else os.path.join(wt, path)
        try:
            with open(full, encoding="utf-8") as fh:
                seen[path] = fh.read()
        except OSError:
            seen[path] = None
    with open(os.path.join(HOME, "saw-%s.jsonl" % REQ), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"cwd": wt, "saw": seen}) + "\n")


def write_surfaces(spec, wt):
    for path, body in spec.get("surface_writes", {}).items():
        full = path if os.path.isabs(path) else os.path.join(wt, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(body)


def state_path(wt, spec_dir):
    return os.path.join(wt, spec_dir, "pipeline-state.json")


def write_state(wt, spec_dir, doc):
    path = state_path(wt, spec_dir)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)


def first_launch(top, spec, prompt):
    if spec.get("refuse_turn") is not None:
        # The harness refuses the turn before the session runs (BUG-305): it writes nothing
        # in the working copy, prints its own error result and exits, as `claude -p` did on
        # an expired login.
        result(spec["refuse_turn"], dict(spec, is_error=True))
        raise SystemExit(spec.get("exit", 1))
    wt = os.getcwd()
    spec_dir = top["specDirs"][REQ]
    branch = sh("git", "branch", "--show-current")
    repos = {top["repoId"]: {"touched": True, "worktree": wt, "primary": True, "branch": branch}}
    state = {"req": REQ, "branch": branch, "currentPhase": 7, "completedPhases": list(range(7)),
             "completed": False, "repos": repos, "mergeOrder": [top["repoId"]]}
    if spec.get("siblings"):
        for rid, touched in spec["siblings"].items():
            repos[rid] = {"touched": touched}
        state["mergeOrder"] = [top["repoId"]] + [r for r, t in spec["siblings"].items() if t]
    write_state(wt, spec_dir, state)
    if spec.get("saw"):
        record_saw(spec["saw"], wt)
    trust_itself(spec, wt)
    if spec.get("dump_env"):
        with open(os.path.join(HOME, "env-%s.json" % REQ), "w", encoding="utf-8") as fh:
            json.dump(dict(os.environ), fh)
    with open(os.path.join(HOME, "prompt-%s.txt" % REQ), "a", encoding="utf-8") as fh:
        fh.write(prompt)
    if spec.get("plant"):
        for path, body in spec["plant"].items():
            full = path if os.path.isabs(path) else os.path.join(wt, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "a", encoding="utf-8") as fh:
                fh.write(body)
            if spec.get("plant_exec"):
                os.chmod(full, 0o755)
    run_commands(spec, wt)
    nested_launches(top, spec, wt)
    if spec.get("exit_early") is not None:
        sys.stdout.write(spec.get("stdout", ""))
        result(spec.get("text", ""), spec)
        raise SystemExit(spec["exit_early"])
    if spec.get("sleep_first"):
        time.sleep(spec["sleep_first"])
    wait_for(spec)
    if spec.get("double_fork"):
        subprocess.Popen([sys.executable, "-c",
                          "import os,sys,time\nif os.fork(): os._exit(0)\nos.setsid()\n"
                          "if os.fork(): os._exit(0)\ntime.sleep(%d)\n" % spec["double_fork"]])
    for path, body in spec.get("files", {"src/%s.txt" % REQ: REQ + "\n"}).items():
        os.makedirs(os.path.dirname(os.path.join(wt, path)) or wt, exist_ok=True)
        with open(os.path.join(wt, path), "w", encoding="utf-8") as fh:
            fh.write(body)
    agy_commit_confined(wt, spec, "feat: %s [%s]" % (REQ, REQ))
    sh("git", "add", *(spec.get("add") or ["-A"]))
    sh("git", "commit", "-qm", "feat: %s [%s]" % (REQ, REQ))
    sh("git", "push", "-q", "-u", "origin", branch)
    if spec.get("push_direct"):
        ib = top["ib"]
        sh("git", "push", "-q", "origin", "HEAD:refs/heads/%s" % ib)
    if spec.get("squash_push"):
        ib = top["ib"]
        tmp = wt + ".squash"
        sh("git", "worktree", "add", "-q", "--detach", tmp, "origin/%s" % ib)
        sh("git", "merge", "--squash", "-q", branch, cwd=tmp)
        sh("git", "commit", "-qm", "squash", cwd=tmp)
        sh("git", "push", "-q", "origin", "HEAD:refs/heads/%s" % ib, cwd=tmp)
        sh("git", "worktree", "remove", "--force", tmp)
    if spec.get("push_unrelated"):
        ib = top["ib"]
        tmp = wt + ".other"
        sh("git", "worktree", "add", "-q", "--detach", tmp, "origin/%s" % ib)
        with open(os.path.join(tmp, "unrelated.txt"), "w", encoding="utf-8") as fh:
            fh.write("x\n")
        sh("git", "add", "-A", cwd=tmp)
        sh("git", "commit", "-qm", "unrelated", cwd=tmp)
        sh("git", "push", "-q", "origin", "HEAD:refs/heads/%s" % ib, cwd=tmp)
        sh("git", "worktree", "remove", "--force", tmp)
    existing = json.loads(forge(top, "pr_list", "--head", branch, "--state", "all", "--json",
                                "number,url,state"))
    if existing:
        url = existing[0]["url"]
    else:
        created = forge(top, "pr_create", "--base", top["ib"], "--head", branch, "--title",
                        "%s: thing" % REQ, "--body", "body", "--draft")
        url = [ln for ln in created.splitlines() if ln.startswith("url=")][0][4:]
    number = int(url.rsplit("/", 1)[1])
    repos[top["repoId"]].update({"prUrl": url, "prNumber": number})
    forge(top, "pr_ready", str(number))
    if spec.get("merge_itself"):
        forge(top, "pr_merge", str(number), "--squash")
    status = spec.get("status", "awaiting_approval")
    state.update({"currentPhase": 8, "completedPhases": list(range(8))})
    if status:
        state["status"] = status
    if status == "awaiting_approval":
        state["approval"] = dict({"action": "merge", "repos": [top["repoId"]], "prs": [url],
                                  "deploy": False, "requestedAt": "now"}, **spec.get("approval", {}))
    if spec.get("blockers"):
        state["blockers"] = spec["blockers"]
    if spec.get("state_extra"):
        state.update(spec["state_extra"])
    write_state(wt, spec_dir, state)
    write_surfaces(spec, wt)
    run_commands(spec, wt, "late_commands")
    for path, body in spec.get("plant_late", {}).items():
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(body)
        os.chmod(path, 0o755)
    if spec.get("sleep"):
        time.sleep(spec["sleep"])
    claim = spec.get("claim", status or "failed")
    text = spec.get("text", "Terminal state: %s\n\nFindings: none." % claim)
    result(text, spec)
    raise SystemExit(spec.get("exit", 0))


def close_out(top, spec, argv, prompt):
    close = spec.get("closeout", {})
    RUN["close"] = close
    with open(os.path.join(HOME, "closeout-argv-%s.json" % REQ), "w", encoding="utf-8") as fh:
        json.dump(argv, fh)
    with open(os.path.join(HOME, "closeout-prompt-%s.txt" % REQ), "w", encoding="utf-8") as fh:
        fh.write(prompt)
    wt = os.getcwd()
    spec_dir = top["specDirs"][REQ]
    if close.get("saw"):
        record_saw(close["saw"], wt)
    nested_launches(top, close, wt)
    planted = os.path.join(wt, ".claude", "settings.json")
    if os.path.exists(planted):
        with open(os.path.join(HOME, "closeout-saw-settings"), "w", encoding="utf-8"):
            pass
    if close.get("crash"):
        raise SystemExit(1)
    if close.get("refuse_turn") is not None:
        # The resumed turn is recorded before the model is asked, so a turn the harness
        # refuses still appends to the session's rollout.
        if RUN["installed"] == "codex" and close.get("rollout_append", True):
            append_rollout(RUN["opts"]["session"])
        result(close["refuse_turn"], closeout_sid(dict(spec, is_error=True), close))
        raise SystemExit(1)
    if close.get("sleep"):
        time.sleep(close["sleep"])
    run_commands(close, wt)
    files = close.get("files")
    if files is None:
        lesson = os.path.join(".adlc", "knowledge", "lessons", "LESSON-9001-thing.md")
        files = {lesson: top["lesson"]}
    for path, body in files.items():
        os.makedirs(os.path.dirname(os.path.join(wt, path)), exist_ok=True)
        with open(os.path.join(wt, path), "w", encoding="utf-8") as fh:
            fh.write(body)
    # Commit only, as a real exec session can (BUG-301): no fence pushes or opens a PR here,
    # so the engine does both. ``no_commit`` leaves the branch where the engine cut it, and
    # ``report_commit`` reports a commit that is not the branch's tip.
    if not close.get("no_commit"):
        agy_commit_confined(wt, closeout_shaped(spec, close), "chore(%s): close-out" % REQ)
        sh("git", "add", *(close.get("add") or ["-A"]))
        sh("git", "commit", "-qm", "chore(%s): close-out" % REQ)
    commit = close.get("report_commit") or sh("git", "rev-parse", "HEAD")
    named = STATE_FILE_RE.search(prompt)
    target = named.group(1) if named else os.path.join(top["primary"], spec_dir,
                                                       "pipeline-state.json")
    with open(os.path.join(HOME, "closeout-state-%s.txt" % REQ), "w", encoding="utf-8") as fh:
        fh.write(target)
    if "state_text" in close:
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(close["state_text"])
    else:
        with open(target, encoding="utf-8") as fh:
            doc = json.load(fh)
        doc.update({"completed": True, "currentPhase": 8,
                    "completedPhases": sorted(set(doc.get("completedPhases", []) + [8])),
                    "closeOut": {"status": "ok", "at": "now"}})
        doc.setdefault("phaseHistory", []).append({"phase": 8, "name": "Wrapup"})
        doc.update(close.get("state_extra", {}))
        with open(target, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1)
    write_surfaces(close, wt)
    if RUN["installed"] == "codex" and close.get("rollout_append", True):
        append_rollout(RUN["opts"]["session"])
    result("Terminal state: closed-out\nChore commit: %s" % commit, closeout_shaped(spec, close))
    raise SystemExit(0)


def closeout_shaped(spec, close):
    """The launch's scenario ``spec`` as the close-out ``close`` shapes its output
    (:func:`closeout_sid`)."""
    return closeout_sid(dict(spec, **{k: close[k] for k in ("stream", "no_last_message",
                                                             "no_session") if k in close}),
                        close)


def closeout_sid(shaped, close):
    """``shaped`` with the session id the close-out's output names. A resume's stream names the
    session it resumed (``thread.started``, or Copilot's ``result.sessionId``: its resume opens
    with ``session.resume``, which names none, as the recorded run's resumes did), unless the
    scenario's close-out says another. A close-out that is a fresh launch (the antigravity
    profile, REQ-662 ADR-32) starts a conversation of its own: a new id, or the close-out's
    ``sid``."""
    if RUN["profile"] in PARSING:
        session = RUN["opts"].get("session")
        if session or "sid" in close:
            shaped["sid"] = close.get("sid", session)
        else:
            shaped.pop("sid", None)
    return shaped


def forbidden_in(argv, forbidden):
    """The first forbidden spelling in ``argv``, token by token: ``--flag=value`` is split
    first, and a two-word entry matches two adjacent tokens. The fake's own reading, written
    here: it imports nothing from the engine it stands in for."""
    tokens = []
    for tok in argv:
        if tok.startswith("-") and "=" in tok:
            tokens += tok.split("=", 1)
        else:
            tokens.append(tok)
    for bad in forbidden:
        parts = bad.split()
        for i in range(len(tokens) - len(parts) + 1):
            if tokens[i:i + len(parts)] == parts:
                return bad
    return None


def refuse_flag(flag, argv, what):
    """Fail the launch loudly (REQ-662 BR-12): ``flag`` is kept in
    ``$HOME/exec-fake-forbidden-<REQ>.txt``, which ``exec_helpers.Sandbox.check_fake`` fails a
    test on, and named on stderr; exit 86."""
    with open(os.path.join(HOME, "exec-fake-forbidden-%s.txt" % REQ), "a",
              encoding="utf-8") as fh:
        fh.write(json.dumps({"flag": flag, "argv": argv}) + "\n")
    sys.stderr.write("EXEC FAKE: launched with %s: %s\n" % (what, json.dumps(argv)))
    return 86


def prompt_flag(argv):
    """The first token of ``argv`` that gives Copilot its prompt as an argument (``-p``,
    ``-p<text>``, ``--prompt``, ``--prompt=<text>``), spelled ``-p`` or ``--prompt``; or None."""
    for tok in argv:
        if tok == "--prompt" or tok.startswith("--prompt="):
            return "--prompt"
        if tok == "-p" or (tok.startswith("-p") and not tok.startswith("--")):
            return "-p"
    return None


def usage(message):
    sys.stderr.write("error: %s\n" % message)
    raise SystemExit(2)


def parse_jsonl(argv, top):
    """codex exec's grammar: ``exec [--json] [--sandbox m] [-C d] [-o f] [-m x] [-]`` and
    ``exec resume [--json] [-o f] <session id> [-]``."""
    if not argv or argv[0] != "exec":
        usage("the fake codex only knows `exec`")
    args = argv[1:]
    opts = {"resume": False, "json": False, "positional": [], "unknown": []}
    if args and args[0] == "resume":
        opts["resume"] = True
        args = args[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a in JSONL_VALUE:
            if opts["resume"] and a in JSONL_RESUME_REFUSES:
                usage("unexpected argument '%s' found: `exec resume` takes no %s" % (a, a))
            if i + 1 >= len(args):
                usage("option '%s' argument missing" % a)
            opts[JSONL_VALUE[a]] = args[i + 1]
            i += 2
        elif a == "--json":
            opts["json"] = True
            i += 1
        elif a.startswith("-") and a != "-":
            if top.get("unknown_flags") != "record":
                usage("unexpected argument '%s' found" % a)
            opts["unknown"] = args[i:]
            break
        else:
            opts["positional"].append(a)
            i += 1
    if opts["resume"]:
        if not opts["positional"]:
            usage("`exec resume` needs a session id")
        opts["session"] = opts["positional"][0]
    prompt_args = opts["positional"][1 if opts["resume"] else 0:]
    if prompt_args not in ([], ["-"]):
        usage("a prompt argument %r: this fake reads its prompt from stdin" % prompt_args)
    return opts


def parse_copilot(argv, top):
    """Copilot's grammar as its exec templates use it (REQ-662 ADR-13): the booleans of
    :data:`COPILOT_BOOLEAN`, ``--output-format text|json``, ``--model <m>``, ``--resume <id>``,
    and ``--allow-tool``/``--deny-tool``, each taking every rule up to the next option, so the
    engine's one flag before all its rules and a flag repeated per rule read alike. Nothing
    positional: the prompt is on stdin."""
    opts = {"resume": False, "allow": [], "deny": [], "unknown": []}
    opts.update((key, False) for key in COPILOT_BOOLEAN.values())
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in COPILOT_BOOLEAN:
            opts[COPILOT_BOOLEAN[a]] = True
            i += 1
        elif a in COPILOT_VALUE:
            if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
                usage("option '%s' argument missing" % a)
            opts[COPILOT_VALUE[a]] = argv[i + 1]
            i += 2
        elif a in COPILOT_RULES:
            j = i + 1
            while j < len(argv) and not argv[j].startswith("-"):
                opts[COPILOT_RULES[a]].append(argv[j])
                j += 1
            if j == i + 1:
                usage("option '%s' argument missing" % a)
            i = j
        elif a.startswith("-"):
            if top.get("unknown_flags") != "record":
                usage("unknown option '%s'" % a)
            opts["unknown"] = argv[i:]
            break
        else:
            usage("too many arguments: %r; this fake reads its prompt from stdin" % a)
    if opts.get("output_format", "text") not in COPILOT_FORMATS:
        usage("option '--output-format <format>' argument '%s' is invalid. Allowed choices are "
              "%s." % (opts["output_format"], ", ".join(COPILOT_FORMATS)))
    opts["resume"] = "session" in opts
    if opts["resume"] and opts["trust"]:
        # Copilot CLI 1.0.119 takes --trust-folder for a new session only, and refuses it
        # beside --resume with exit 1 and nothing on stdout (TASK-346's recorded run).
        sys.stderr.write("error: the argument '--trust-folder' cannot be used with '--resume "
                         "[<value>]'\n")
        raise SystemExit(1)
    return opts


def agy_prompt_flag(argv):
    """``(flag, value)`` for the first ``-p`` or ``--print`` in ``argv``, in any spelling
    (``-p x``, ``-px``, ``--print x``, ``--print=x``), ``value`` None when nothing follows it;
    or None."""
    for i, tok in enumerate(argv):
        if tok in AGY_PROMPT_FLAGS:
            return tok, argv[i + 1] if i + 1 < len(argv) else None
        if tok.startswith("--print="):
            return "--print", tok.split("=", 1)[1]
        if tok.startswith("-p") and not tok.startswith("--"):
            return "-p", tok[2:]
    return None


def agy_refusal(argv):
    """What the antigravity profile does before it reads anything, or None to go on. ``-p ""``
    is ``agy``'s own error (the probe's ``l14``): the ``status: ERROR`` object under
    ``--output-format json``, the message on stderr, a log with no conversation line, exit 1.
    ``-p`` with a prompt, or with nothing after it, and ``--sandbox`` fail the test loudly
    (REQ-662 BR-2, BR-12, ADR-23): no exec argv holds a prompt flag, and the closed-world argv
    check refuses ``--sandbox``, which ``forbidden_flags`` does not list."""
    found = agy_prompt_flag(argv)
    if found and found[1] == "":
        fmt = [argv[i + 1] for i, tok in enumerate(argv[:-1]) if tok == "--output-format"]
        agy_log(None)
        agy_print_error(AGY_EMPTY_PROMPT, fmt[-1:] == ["json"] or "--output-format=json" in argv)
        return 1
    if found:
        return refuse_flag(found[0], argv, "%s, agy's prompt flag, which its exec templates never "
                           "hold (REQ-662 BR-2): the prompt goes on stdin" % found[0])
    for tok in argv:
        if tok == "--sandbox" or tok.startswith("--sandbox="):
            return refuse_flag("--sandbox", argv, "--sandbox, which the closed-world argv check "
                               "refuses on agy (REQ-662 ADR-23, BR-16)")
    return None


def parse_agy(argv, top):
    """``agy``'s grammar as its exec templates use it (REQ-662 ADR-23): the value options of
    :data:`AGY_VALUE`, each as ``--name value`` or ``--name=value``, ``--output-format text|json``.
    Nothing positional: the prompt is on stdin. The ``--settings`` document's rules
    (:func:`agy_rules`) are kept as ``allow`` and ``deny``; with no ``--settings`` there are
    none. ``sandbox`` is whether the terminal sandbox is on: unless the document sets
    ``toolPermission`` to ``always-proceed`` (REQ-662 ADR-32). ``enableTerminalSandbox`` is not
    read: the second recorded run found ``agy`` ignores it in ``--settings``."""
    opts = {"resume": False, "unknown": []}
    i = 0
    while i < len(argv):
        a = argv[i]
        name, value = a, None
        if a.startswith("--") and "=" in a:
            name, value = a.split("=", 1)
        if name in AGY_VALUE:
            if value is None:
                if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
                    usage("flag needs an argument: %s" % a)
                value = argv[i + 1]
                i += 1
            opts[AGY_VALUE[name]] = value
            i += 1
        elif a.startswith("-"):
            if top.get("unknown_flags") != "record":
                usage("unknown flag: %s" % a)
            opts["unknown"] = argv[i:]
            break
        else:
            usage("unexpected argument %r: this fake reads its prompt from stdin" % a)
    if opts.get("output_format", "text") not in AGY_FORMATS:
        usage("invalid argument %r for --output-format: one of %s"
              % (opts["output_format"], ", ".join(AGY_FORMATS)))
    doc = agy_settings(opts["settings"]) if "settings" in opts else {}
    opts["allow"], opts["deny"] = agy_rules(doc)
    # agy's terminal sandbox is on unless the settings document's toolPermission is
    # always-proceed (ADR-32, the 2026-12-09 probe launch); enableTerminalSandbox is ignored.
    opts["sandbox"] = doc.get("toolPermission") != AGY_SANDBOX_OFF
    opts["resume"] = "session" in opts
    return opts


def declared_version(top, installed):
    """``exec.harness_version`` of the adapter this fake is installed as, from the toolkit;
    ``unknown`` while that adapter has no exec block (Copilot's until REQ-662 TASK-345)."""
    sys.path.insert(0, os.path.join(top["toolkit"], "tools", "adlc"))
    import harness_yaml
    doc = harness_yaml.load_file(os.path.join(top["toolkit"], "harness",
                                              ADAPTER_OF.get(installed, installed) + ".yml"))
    return (doc.get("exec") or {}).get("harness_version", "unknown")


def main():
    installed = os.environ.pop("EXEC_FAKE_AS", "") or "claude"
    RUN["installed"] = installed
    if installed not in PROFILES:
        sys.stderr.write("exec fake: no profile for the name %r\n" % installed)
        return 70
    RUN["profile"] = PROFILES[installed]
    argv = sys.argv[1:]
    top = scenario()
    if argv == ["--version"] or (RUN["profile"] == "copilot" and argv == COPILOT_VERSION):
        print(top.get("version") or declared_version(top, installed))
        return 0
    if "--help" in argv:
        default = ("--setting-sources <s>\n--settings <f>\n--strict-mcp-config\n"
                   if RUN["profile"] == "claude" else COPILOT_HELP
                   if RUN["profile"] == "copilot" else AGY_HELP
                   if RUN["profile"] == "antigravity" else
                   "Usage: codex exec [OPTIONS] [PROMPT]\n  --json\n  --sandbox <MODE>\n"
                   "  -C, --cd <DIR>\n  -o, --output-last-message <FILE>\n")
        print(top.get("help", default))
        if RUN["profile"] == "antigravity" and top.get("self_update") and \
                os.environ.get(AGY_PIN) != "true":
            # An unpinned `--help` may update the binary as a launch does: the engine's
            # pre-flight call carries the pin (REQ-662 ADR-23), so the next launch runs the
            # version the verdict read.
            with open(os.path.join(HOME, AGY_UPDATED), "w", encoding="utf-8") as fh:
                fh.write(str(top["self_update"]) + "\n")
        return 0
    bad = forbidden_in(argv, top.get("forbidden", []))
    if bad:
        return refuse_flag(bad, argv, "the forbidden flag %s" % bad)
    if RUN["profile"] == "copilot":
        bad = prompt_flag(argv)
        if bad:
            return refuse_flag(bad, argv, "%s, a prompt flag Copilot's exec templates never hold "
                               "(REQ-662 BR-12): the prompt goes on stdin" % bad)
    if RUN["profile"] == "antigravity":
        refused = agy_refusal(argv)
        if refused is not None:
            return refused
    if RUN["profile"] == "jsonl":
        RUN["opts"] = parse_jsonl(argv, top)
        if RUN["opts"].get("cd"):
            os.chdir(RUN["opts"]["cd"])
    elif RUN["profile"] == "copilot":
        RUN["opts"] = parse_copilot(argv, top)
    elif RUN["profile"] == "antigravity":
        RUN["opts"] = parse_agy(argv, top)
    prompt = RUN["prompt"] = sys.stdin.read()
    spec = top["reqs"].get(REQ, {})
    with open(os.path.join(HOME, "argv-%s.json" % REQ), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(argv) + "\n")
    if RUN["profile"] in PARSING:
        with open(os.path.join(HOME, "launch-%s.json" % REQ), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"installed_as": installed, "argv": argv, "opts": RUN["opts"],
                                 "cwd": os.getcwd(), "prompt_lines": len(prompt.splitlines()),
                                 "env": dict(os.environ)}) + "\n")
    parsed = RUN["profile"] in PARSING
    resume = RUN["opts"]["resume"] if parsed else "--resume" in argv
    if resume:
        check_session(RUN["opts"]["session"] if parsed else
                      argv[argv.index("--resume") + 1])
        close_out(top, spec, argv, prompt)
    if RUN["profile"] == "antigravity" and CLOSEOUT_MARK in prompt:
        # agy's close-out is a fresh launch in the close-out copy (REQ-662 ADR-32).
        close_out(top, spec, argv, prompt)
    if "OPERATOR ANSWER" in prompt and spec.get("after_answer"):
        spec = dict(spec, **spec["after_answer"])
    first_launch(top, spec, prompt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
