#!/usr/bin/env python3
"""harness_adapter — the harness adapter schema and its one loader (REQ-657 BR-1).

A harness is data: ``harness/<name>.yml`` declares where each surface lives, what
format it is written in, how canonical tool and model names map, what the
harness's permission matcher can express, and its hook events. Every ``adlc
harness`` verb, ``adlc agents render --harness``, the doctor and both lints load
adapters through :func:`load_adapter` and nothing else, so a field the schema does
not know is refused in one place (LESSON-716).

The canonical sources rendered through an adapter are loaded here too:
``templates/permissions.yml`` (:func:`load_permissions`) and
``templates/hooks.yml`` (:func:`load_hooks`).

Pure standard library (LESSON-395): the doctor loads adapters before any venv
exists, so the YAML is read by ``harness_yaml``, never PyYAML.

Adapter discovery (ADR-2): ``harness/<name>.yml`` exists only for the names
``adlc harness detect`` knows. Any other adapter loads only from an explicit
``--adapter-path <file>``, which ``install --all`` and ``/init`` never take.
"""

import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import harness_yaml  # noqa: E402
import sandbox_roots  # noqa: E402
import session_record  # noqa: E402

#: The schema versions this loader reads. A bump adds optional fields; a field
#: every adapter must carry is added to ``harness/claude.yml`` by the bumping REQ.
#: Version 2 (REQ-656) adds ``paths.<surface>.also``, ``hook_output``,
#: ``fidelity_notes`` and ``doctor_rows[].fact``, each refused under version 1.
#: Version 3 (REQ-655) adds the ``config`` surface, TOML ``write_mode: merge``,
#: ``capabilities.unmatched_shapes`` and ``unmatched_default``, the ``by_hand`` half
#: of a ``deny_under_allow`` record, ``doctor_rows[].requires`` and a marker row's
#: ``legacy_marker``, and makes ``sandbox_can_reach_common_gitdir`` required.
#: Version 4 (REQ-658) adds ``hook_cwd``, ``hook_output_envelope``, a rendered ``skills``
#: surface and ``capabilities.fence_unmatchable``, and doctor SKIPs an adapter with nothing
#: rendered. Each field is optional and refused under an older version, so no earlier
#: adapter changes.
#: ``model_family`` (REQ-722) is the one optional key read at every version, with no bump.
#: Every shipped adapter declares it, and a version is not only a field gate: schema 3 makes
#: ``sandbox_can_reach_common_gitdir`` required (Copilot records it, optional at 2) and changes
#: what ``restores`` passes, and schema 4 lets the doctor SKIP an adapter with nothing
#: rendered, which is always true of claude's user scope. Moving claude, codex and copilot
#: to a fifth version to carry one key would change their doctor and render. An
#: absent key reads ``unknown``, which is what an older adapter means.
#: ``capabilities.printed_read_roots`` (REQ-732) is read from version 2 with no bump, for the
#: same reason: Copilot, the adapter that carries it, declares version 2. So is
#: ``capabilities.printed_read_grant`` (REQ-736), which says how those roots are granted.
KNOWN_SCHEMA_VERSIONS = (1, 2, 3, 4)

SURFACES = ("agents", "permissions", "hooks", "instructions", "skills", "config")
#: The surface by name, for code that treats it specially. A schema key, never a directory.
SKILLS_SURFACE = "skills"
SCOPES = ("project", "user")
RENDER_SCOPES = ("project", "user", "exec", "printed")
MODES = ("rendered", "printed", "mounted", "unsupported")
WRITE_MODES = ("create", "merge")
CANONICAL_EVENTS = ("session-start", "session-compact", "subagent-start")
PAYLOAD_ITEMS = ("session_id", "cwd", "transcript_path")
GRANULARITIES = ("subcommand", "token-prefix", "prefix", "command-base")
RESTRICTIONS = ("enforced", "readonly-only", "none")
SHAPES = ("prefix", "git-c", "env-prefix", "shell-opener")
#: A ``deny_under_allow`` record's ``result``. ``fail`` is a measured result like ``pass``,
#: and the fidelity check compares both with the result file (REQ-732 ADR-7).
DUA_RESULTS = ("pass", "fail", "unverified")
#: The results a probe measured, each of which must equal the committed result file.
MEASURED_DUA_RESULTS = ("pass", "fail")
#: What ``capabilities.printed_read_roots`` may name: directories of the toolkit clone, never
#: the whole clone. ``skills`` is one directory per skill, the set the skills view links; the
#: others are the directory of that name. Each is resolved to a path only when the line is
#: printed, so no committed file carries a home path (REQ-732 ADR-9).
PRINTED_READ_ROOTS = ("skills", "partials", "templates")
#: How ``capabilities.printed_read_grant`` grants the printed read roots (REQ-736 ADR-8):
#: ``add-dir`` prints one ``--add-dir <path>`` per resolved root, ``read-rule`` one
#: ``--allow-tool 'read(<path>/**)'``. Which one a line may carry is decided by the committed
#: ``read-root`` probe rows, never by the adapter alone (``harness_render.read_grant_problem``).
PRINTED_READ_GRANTS = ("add-dir", "read-rule")
#: The permissions formats whose printed line carries a read allow. A root on any other
#: format would load, render and pass every check while granting nothing (LESSON-757).
READ_ROOT_FORMATS = ("copilot-tool-flags",)
DENY_RENDERS = ("confirm", "deny", "unsupported")
TRUST_MECHANISMS = ("none", "flag", "user-config-entry", "trusted-folders-file")
YES_NO = ("yes", "no")
ALIASES = ("opus", "sonnet", "haiku")
DOCTOR_ROW_KINDS = ("path-exists", "marker-present", "equals-render")
ROW_REQUIRES = ("delegation",)
BY_HAND = ("strictest-wins", "allow-wins", "unverified")
UNMATCHED_DEFAULTS = ("sandbox",)
FIDELITY_VERDICTS = ("inexpressible", "deny-unsupported", "residual:exact-deny")
#: The one deny_under_allow record Rule A grandfathers: Claude's ask-over-allow
#: precedence that the pinned template set already relies on (BR-7, BR-8).
GRANDFATHERED = ("claude", "prefix")
#: Tokens that, alone, are a first-token wildcard over every shell line (BR-8).
FIRST_TOKEN_WILDCARDS = ("if", "sh", "bash", "zsh")
#: First tokens no rendered routine allow may have: each one runs its arguments as
#: a command, so an allow on it is a wildcard allow (REQ-656 BR-2). ``.`` and ``source``
#: run a file as shell code and ``[`` opens every partial-sourcing fence (REQ-682 BR-7):
#: ``Bash(. :*)`` and ``Bash(source:*)`` are refused like ``Bash(eval:*)``.
FORBIDDEN_FIRST_TOKENS = FIRST_TOKEN_WILDCARDS + ("env", "xargs", "eval", "exec", "sudo", "time",
                                                  "command", "nohup", "node", ".", "source", "[")
#: ...and the same for any token starting with one of these (``python3``).
FORBIDDEN_FIRST_TOKEN_PREFIXES = ("python",)
#: An env-assignment first token (``NAME=value``), refused for every harness (REQ-662 BR-3).
#: Claude strips the prefix before matching, so there an allow on it is inert (REQ-682 row
#: 14); a harness that matches the raw text would admit any command after the assignment.
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def first_token_problem(token):
    """Why ``token`` may not open an allow, or None: it runs its arguments (REQ-656 BR-2,
    REQ-682 BR-7), or it is an env assignment (REQ-662 BR-3)."""
    token = str(token)
    if token in FORBIDDEN_FIRST_TOKENS or token.startswith(FORBIDDEN_FIRST_TOKEN_PREFIXES):
        return "runs its arguments"
    if ENV_ASSIGN_RE.match(token):
        return "is an env assignment"
    return None


#: The ExecAdapter block (REQ-659 BR-3), widened by REQ-662 (ADR-1). Version 1 was REQ-659's
#: shape; version 2 reshapes ``working_copy``, ``resume`` and ``output`` and adds the ExecBlock
#: keys. The loader reads version 2 only: a version-1 block is refused, never half-read.
EXEC_SCHEMA_VERSION = 2
EXEC_WORKING_COPIES = ("worktree", "clone", "orchestrator-git")
EXIT_CLASSES = ("ok", "denied", "timeout", "error")
#: The engine-wide vocabulary every adapter carries (BR-8); REQ-662 adds each
#: harness's equivalents to its own list.
ENGINE_FORBIDDEN_FLAGS = ("--dangerously-skip-permissions",
                          "--allow-dangerously-skip-permissions",
                          "--permission-mode bypassPermissions", "--yolo", "--force",
                          "--allow-all")
#: How a block's ``status`` is earned (REQ-662 BR-11): from the probe result file, or, for a
#: block that predates the probe gate, from its own recorded evidence (BR-1).
EXEC_VERIFICATIONS = ("probes", "recorded")
EXEC_STATUSES = ("verified", "unverified")
#: A REQ-664 ProbeResult status, as ``exec.probes`` copies it.
PROBE_STATUSES = ("pass", "fail", "unknown", "n/a")
PROMPT_DELIVERIES = ("stdin",)
#: The ``stdin-prompt`` probe's variants (REQ-664). Which one a launch implements is read from
#: the adapter's own ``prompt_flag`` tokens: present in ``launch`` or absent.
PROMPT_VARIANTS = ("with-prompt-flag", "without-prompt-flag")
CONTEXT_DELIVERIES = ("hooks", "prompt")
#: ``settings`` (REQ-662 ADR-22): both tiers in the engine's run-dir settings document only,
#: which the argv names through ``config_isolation``'s ``{settings}``, with no flag pairs.
ALLOW_RENDERS = ("flags", "file", "settings")
EXEC_DENY_RENDERS = ("flags", "file", "settings", "none")
RULES_RELOADS = ("startup", "live", "unknown")
TIMEOUT_DELEGATES = ("supported", "unsupported")
#: The shortest verified shell timeout a delegated ``adlc-read`` fits in (REQ-662 BR-10).
DELEGATE_MIN_TIMEOUT_S = 120
#: ``claude``: ``exec_matcher`` models the harness's statement matching; ``none``: nothing does.
MATCHERS = ("claude", "none")
#: The ``exec.matcher`` values ``exec_matcher`` models: only on these can a fence be judged
#: ``direct`` and an extra allow be vetted. Any other value, ``none`` included, is modelled by
#: nothing (REQ-662 BR-3, ADR-8). ``ExecAdapter.has_matcher`` reads it, and the census asks
#: that property, so neither module imports the other for it.
MODELLED_MATCHERS = ("claude",)
#: ``exec.sandbox_write.mechanism`` (REQ-726 ADR-3): how a sandboxing adapter lets a command no
#: rule matches commit inside the sandbox. ``writable-roots``: the engine names, file by file,
#: the paths a commit of the working copy writes as the harness's writable roots (ADR-1).
SANDBOX_WRITE_MECHANISMS = ("writable-roots",)
#: The probe rows a sandbox-write declaration may cite (REQ-726 ADR-2, BR-7).
SANDBOX_WRITE_PROBES = ("git-write-worktree/sandboxed-commit",)
#: A writable root is a template: it starts with one of these and holds no other placeholder.
ROOT_PREFIXES = ("{admin}/", "{common}/")
ROOT_PLACEHOLDERS = ("{admin}", "{common}", "{branch}")
#: What no writable root may name as its first segment under ``{admin}/`` or ``{common}/``,
#: bare or as its ``.lock`` file, in any case (REQ-726 BR-5): the repository's config, the
#: hooks, ``info/``, the pointer files, a working copy's own config, the packed refs, and
#: ``worktrees/``, which holds the other working copies (the run's own is ``{admin}``).
NEVER_WRITABLE = ("config", "hooks", "info", "commondir", "gitdir", "config.worktree",
                  "packed-refs", "worktrees")
#: ``exec.exits[].reason`` (REQ-726 BR-8): why a routine command leaves the sandbox.
EXIT_REASONS = ("network", "write-outside")
OUTPUT_FORMATS = ("json", "jsonl-stream")
OUTPUT_SOURCES = ("stdout", "file")
#: ``exec.fence_runner_env`` (REQ-662 ADR-14): whether the harness runs the fence runner with an
#: environment the model set (``X=1 <runner> …``). ``refused`` is the default; ``admitted`` is
#: a declaration the verdict checks, and the loader refuses it on a sandboxing adapter.
FENCE_RUNNER_ENVS = ("admitted", "refused")
FENCE_RUNNER_ENV_DEFAULT = "refused"
#: ``exec.fence_runner_launcher`` (REQ-662 stage 2, copilot-exec-manual.md fact 3): what a
#: session calls the fence runner by. ``none``, the default, is the runner itself under
#: ToolkitRoot. ``temp`` is a launcher the engine writes under the system temp directory before
#: each launch and resume, which execs the vetted runner with its arguments unchanged, for a
#: harness that lets a command touch only the working directory and the temp directory. The
#: loader refuses ``temp`` on a sandboxing adapter.
FENCE_RUNNER_LAUNCHERS = ("none", "temp")
FENCE_RUNNER_LAUNCHER_DEFAULT = "none"
#: ``exec.trust_watch.format`` (REQ-662 ADR-15): how the watched user config is read.
#: ``json-comments`` is strict JSON after whole-line ``//`` comments.
TRUST_WATCH_FORMATS = ("json-comments",)
#: ``exec.trust_watch``'s keys, every one required.
TRUST_WATCH_KEYS = ("path", "format", "key")
#: The booleans the loader reads, spelled as written (see ``shell_timeout_s.verified``).
BOOLEANS = ("true", "false")
#: ``exec.denial_continues`` when a block does not declare it (REQ-662 ADR-16).
DENIAL_CONTINUES_DEFAULT = "false"
#: ``exec.close_out`` (REQ-662 ADR-32): how the engine starts the close-out session. ``resume``
#: resumes the REQ's own session in the close-out copy; ``launch`` starts a fresh session there
#: from the ``launch`` template, for a harness whose resume runs in the launch's working copy.
CLOSE_OUTS = ("resume", "launch")
CLOSE_OUT_DEFAULT = "resume"
#: The top-level settings key ``exec.settings_values`` never names besides the first segment of
#: a ``settings_keys`` path (REQ-662 ADR-32): a value there would carry hooks, not pin a key.
SETTINGS_VALUES_REFUSED = ("hooks",)
#: An ``exec.settings_values`` string a YAML reader would type as null, a boolean or a number,
#: under the YAML 1.2 core schema or YAML 1.1's types: null (``~``, ``null``, ``Null``,
#: ``NULL``), ``True``, ``TRUE``, ``False`` and ``FALSE``, YAML 1.1's ``yes``, ``no``, ``on``,
#: ``off``, ``y`` and ``n`` in any case, a float, ``.inf`` and ``.nan``, a signed integer, and
#: the integers ``0x1f``, ``0o17``, ``0b101``, ``1_000`` and ``1:30`` (base 60). The subset
#: types only ``-?[0-9]+`` (an integer) and keeps every other plain scalar a string, which
#: :func:`settings_value` writes as ``true`` and ``false`` or as that string, so the settings
#: document would carry a string where the file seems to say null, ``off`` or ``0.5``. Quoting
#: does not help, since a quoted scalar reads as the same string: such a string cannot be
#: pinned. A string that is ``-?[0-9]+`` can only have been quoted, so it means the string and
#: passes.
_SETTINGS_VALUE_UNTYPED_RE = re.compile(
    r"^(?!-?[0-9]+\Z)(?:~|null|Null|NULL|True|TRUE|False|FALSE|(?i:y|n|yes|no|on|off)"
    r"|[-+]?(?:\.[0-9_]+|[0-9][0-9_]*(?:\.[0-9_]*)?)(?:[eE][-+]?[0-9]+)?"
    r"|[-+]?0(?:x[0-9a-fA-F_]+|o[0-7_]+|b[01_]+)"
    r"|[-+]?[0-9][0-9_]*(?::[0-5]?[0-9])+(?:\.[0-9_]*)?"
    r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))\Z")
#: The top-level ``version_lookup`` when an adapter declares none (REQ-662 ADR-12): the
#: binary's ``--version``, with no variable set.
VERSION_LOOKUP_DEFAULT = {"argv": ["--version"], "env": {}}
#: A variable an adapter names in ``env_set``, ``forbidden_env`` or ``version_lookup.env``.
_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*\Z")
#: The prefix of the engine's own variables (``ADLC_EXEC_RUN``, ``ADLC_DISABLE_DELEGATE``…):
#: no adapter sets one.
ENGINE_ENV_PREFIX = "ADLC_"
#: Every variable the engine sets in a launch's child itself, after the adapter's lists and its
#: ``env_set`` are in (REQ-662 ADR-12), a name ending ``_`` standing for each name it starts:
#: ``exec_adapter.ExecAdapter.child_env`` sets the run, the delegation opt-out and the child's
#: forge credentials, and ``sprint_exec.Orchestrator._child_env`` the run tag, the sandbox
#: wording and, on a sandboxing adapter, git's numbered config pins. The one list the loader
#: refuses ``env_set`` names from and the engine holds its own child environment to
#: (:func:`engine_env`): a name the engine sets in one launch mode only (``GH_TOKEN`` under
#: shared credentials when the operator's shell has none) would otherwise keep the adapter's
#: value in that mode.
ENGINE_ENV = (ENGINE_ENV_PREFIX, "GH_TOKEN", "GH_CONFIG_DIR", "GIT_CONFIG_COUNT",
              "GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")
#: The keys of ``output.denials.command`` under ``jsonl-stream`` (REQ-662 ADR-16): where the
#: command a denial refused is read. ``join`` is required when ``event`` is not the denial's
#: own event.
DENIAL_COMMAND_KEYS = ("event", "key", "join")
#: A ``bypass_config_keys`` path-keyed map (REQ-662 ADR-18): ``{map, entry, covers}``, every
#: key required. ``covers`` says which checked paths an entry keyed by a path applies to. No
#: shipped adapter declares ``ancestor`` (Copilot narrowed to ``exact`` on the recorded run's
#: evidence); it is kept for a harness whose saved approval applies below its location.
BYPASS_MAP_KEYS = ("map", "entry", "covers")
BYPASS_COVERS = ("ancestor", "exact")
_EXEC_REQUIRED = ("working_copy", "trust_grant", "launch", "forbidden_flags", "exit_codes",
                  "output", "env_passthrough", "engine_deny", "fence_runner",
                  "harness_version", "verification", "status", "prompt_delivery",
                  "prompt_flag", "prompt_variant", "context_delivery", "allow_render",
                  "deny_render", "user_policy_file", "config_surfaces", "rules_reload",
                  "bypass_config_keys", "shell_timeout_s", "matcher")
#: The keys the render forms read (REQ-662 ADR-1, ADR-22), per key: each form ``(axis, value)``
#: that reads it, and whether that form requires it. A key is required where a form that
#: requires it applies, and refused only where no form that reads it applies, so a key two
#: forms read (``shell_rule`` under ``flags`` and ``settings``) is legal on either and a block
#: carries no field the engine would never read. ``config_isolation`` is not here: it is a
#: general key, legal on every form, which ``settings`` only makes required
#: (:func:`_exec_settings_form`).
_EXEC_FORM_KEYS = {
    "allow_flag": ((("allow_render", "flags"), True),),
    "shell_rule": ((("allow_render", "flags"), True), (("allow_render", "settings"), True)),
    "settings_keys": ((("allow_render", "flags"), True), (("allow_render", "settings"), True)),
    "shell_rule_exact": ((("allow_render", "flags"), False),
                         (("allow_render", "settings"), False)),
    "rule_file": ((("allow_render", "file"), True),),
    "deny_flag": ((("deny_render", "flags"), True),),
    # REQ-662 ADR-32: values the engine pins in its own settings document.
    "settings_values": ((("allow_render", "settings"), False),),
}
#: Claude's file tools. A bare name in an allow list admits the tool on every path (BUG-265).
EXEC_FILE_TOOLS = ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Glob", "Grep")

_EXEC_KEYS = set(_EXEC_REQUIRED) | {
    "exec_schema_version", "trust_notice", "resume", "add_dir_flag", "allow_tools",
    "allow_extra", "allow_extra_exact", "auth_env", "config_isolation",
    "config_isolation_help", "sandbox_refuse", "residuals", "file_rules", "probes",
    "operator_flags", "denied_stderr", "sandbox_write", "exits", "session_record",
    # REQ-662 stage 2 (ADR-12, ADR-14, ADR-15, ADR-16).
    "env_set", "forbidden_env", "fence_runner_env", "trust_watch", "denial_continues",
    # copilot-exec-manual.md fact 3: the runner reached through a launcher under temp.
    "fence_runner_launcher",
    # The verify findings (F3): user directories whose files the harness loads in every
    # repository, which must hold none.
    "bypass_config_dirs",
    # REQ-662 ADR-21: the child's GH_TOKEN is the harness's own login too.
    "child_token_login",
    # REQ-662 ADR-24: where the session transcript a denial is read from lives.
    "denial_transcript",
    # REQ-662 ADR-32: a close-out that is a fresh launch, not a resume.
    "close_out",
    # REQ-662 ADR-32: user files whose presence alone refuses a launch.
    "bypass_config_files",
    # REQ-742 ADR-6: where the session transcript the session's own token usage is read from
    # lives, and which records carry it.
    "usage_transcript"} | set(_EXEC_FORM_KEYS)
_EXEC_OUTPUT_REQUIRED = ("format", "source", "final_message", "session_id")
#: Where the parsed output holds each field. ``denials`` is the list a run's refusals land in.
#: ``error_message`` is the harness's own message on a turn it ended itself, kept apart from the
#: model's final message (BUG-309). ``sandboxed`` is the object of the harness's own tool record
#: under which ``sandboxApplied`` says a call ran in its sandbox (REQ-662 ADR-14): read only
#: there, so a model-written argument holding the key counts for nothing; a block without it is
#: read anywhere under a ``toolTelemetry`` object, which can only count more. It is declared
#: under ``format: jsonl-stream`` only.
_EXEC_OUTPUT_PATHS = ("session_id", "final_message", "is_error", "num_turns", "cost", "denials",
                      "error_message", "sandboxed")
#: The one stream field that may also carry ``match`` (REQ-662 ADR-16): the substrings that make
#: a record at ``{event, key}`` a denial, read from every event of that type.
_EXEC_OUTPUT_MATCHED = ("denials",)
#: The keys of ``format: jsonl-stream`` alone: required under it and refused under any other
#: format, so no block carries one optionally. ``terminal_event`` is the event ``type`` a
#: complete stream carries. A stream without one was cut short, which is a parse failure
#: (REQ-662 BR-6); without the key, a stream cut between two whole lines would parse as
#: complete, so the parser indexes it rather than reading a default.
_EXEC_OUTPUT_STREAM_ONLY = ("terminal_event",)
#: Optional, and refused under any format but ``jsonl-stream``: ``failed_event`` is the event
#: ``type`` a stream ends with when the harness ended the turn itself (Codex's ``turn.failed``,
#: BUG-309). A stream that carries it is whole, and its result is ``is_error`` true; it must
#: not be ``terminal_event``, or every completed turn would read as failed.
_EXEC_OUTPUT_STREAM_OPTIONAL = ("failed_event",)
#: Optional, and refused under any format but ``json``: ``status`` is ``{key, ok}``, the key
#: path of the harness's own outcome in the result object and the value it holds on success
#: (REQ-662 ADR-23). Every key is required.
_EXEC_OUTPUT_JSON_ONLY = ("status",)
OUTPUT_STATUS_KEYS = ("key", "ok")
#: The one placeholder ``final_message`` names under ``source: file``: the engine fills it
#: with a file in the run directory, so the harness writes no last message anywhere else.
_LAST_MESSAGE = "{last_message}"
_EVENT_TYPE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")
_KEY_PATH_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")
_FLAG_NAME_RE = re.compile(r"^--?[A-Za-z0-9][A-Za-z0-9-]*$")
_USER_PATH_PREFIXES = ("$HOME/", "$ADLC_HOME/")
#: A toolkit-relative path, as ``exec.fence_runner`` names the fence runner (REQ-682 ADR-8).
_TOOLKIT_REL_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
_ROOT_PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")
#: A quote or backslash would end or escape the TOML string a root is written into.
_ROOT_UNSAFE_RE = re.compile(r'["\\\x00-\x1f\x7f]')

#: Every format an adapter may name, with what the loader needs to know of it.
#: ``harness_render.FORMATS`` implements each one; a test holds the two equal.
FORMATS = {
    "claude-settings-json": {"json": True, "surfaces": ("permissions", "hooks"),
                             "renders_exact": True},
    "rules-json": {"json": True, "surfaces": ("permissions",), "renders_exact": False},
    "claude-agent-md": {"json": False, "surfaces": ("agents",), "renders_exact": False},
    "agents-md": {"json": False, "surfaces": ("instructions",), "renders_exact": False},
    "claude-md-import": {"json": False, "surfaces": ("instructions",),
                         "renders_exact": False},
    # Copilot CLI (REQ-656). The allowlist is a printed line: Copilot has no committed
    # form. A bare `shell(<argv>)` is at most as wide as `shell(<argv>:*)`, so an
    # exact routine entry stays bare; a deny is always spelled `:*` (ADR-2).
    "copilot-tool-flags": {"json": False, "surfaces": ("permissions",),
                           "renders_exact": True},
    "copilot-hooks-json": {"json": True, "surfaces": ("hooks",), "renders_exact": False},
    "copilot-agent-md": {"json": False, "surfaces": ("agents",), "renders_exact": False,
                         "agent_suffix": ".agent.md"},
    # Codex CLI (REQ-655). A prefix_rule has no exact form, so an exact entry widens, and a
    # pattern token is matched as itself: a `*` in it is no glob (REQ-662 BR-4).
    "starlark-prefix-rule": {"json": False, "surfaces": ("permissions",),
                             "renders_exact": False, "user_delegation": True,
                             "literal_tokens": True},
    "codex-hooks-json": {"json": True, "surfaces": ("hooks",), "renders_exact": False},
    # `trust_entry`: the format exec_trust's per-run `[projects."<path>"]` table is spelled for
    # (REQ-662 BR-5), so the one a `trust_grant: user-config-entry` user config may have.
    "codex-config-toml": {"json": False, "toml": True, "surfaces": ("config",),
                          "renders_exact": False, "trust_entry": True},
    "toml-role": {"json": False, "surfaces": ("agents",), "renders_exact": False,
                  "agent_suffix": ".toml", "agent_toml": True},
    # Named for their shape (REQ-658 ADR-5). A map of named hooks with flat handler
    # lists; `action(target)` rules, printed; agent files whose `tools:` is a YAML list,
    # in a directory the user also writes to; a file that lists directories of skills.
    "named-hooks-json": {"json": True, "surfaces": ("hooks",), "renders_exact": False},
    "action-rules-json": {"json": True, "surfaces": ("permissions",), "renders_exact": False},
    "yaml-tools-agent-md": {"json": False, "surfaces": ("agents",), "renders_exact": False,
                            "agent_tools_list": True, "agent_header": True},
    "skills-entries-json": {"json": True, "surfaces": ("skills",), "renders_exact": False},
}

_TOP_KEYS = {
    "name", "schema_version", "binary", "paths", "formats", "tool_map", "tier_map",
    "accepted_fidelity", "deny_tier_render", "default_mode_map", "exec", "trust",
    "sandbox_can_reach_common_gitdir", "hook_events", "hook_timeout_unit",
    "hook_payload", "doctor_rows", "capabilities", "hook_output", "fidelity_notes",
    "hook_cwd", "hook_output_envelope", "model_family", "version_lookup", "project_deny",
}
_REQUIRED_TOP = ("name", "schema_version", "binary", "paths", "formats", "tool_map",
                 "tier_map", "deny_tier_render", "trust", "hook_events", "hook_payload",
                 "capabilities")
_SURFACE_KEYS = {"user", "project", "mode", "write_mode", "owned_keys", "read_by", "also",
                 "values", "refuse", "refuse_keys", "user_owned"}
_CONFIG_KEYS = ("values", "refuse", "refuse_keys", "user_owned")
_CAP_KEYS = {"deny", "subagent_start_hook", "compact_rehook", "agent_tool_restriction",
             "allowlist_granularity", "committable_allowlist", "git_c_spelling",
             "never_restore", "deny_under_allow", "fence_broad_spelling",
             "readonly_marker", "unmatched_shapes", "unmatched_default",
             "fence_unmatchable", "printed_read_roots", "printed_read_grant"}
_CAP_REQUIRED = ("deny", "subagent_start_hook", "compact_rehook", "agent_tool_restriction",
                 "allowlist_granularity", "committable_allowlist")
_DUA_KEYS = ("mechanism", "result", "harness_version", "source")
_LITERAL_HOME_RE = re.compile(r"(^/(Users|home|root|var|private)/)|(^~)")
_ID_RE = re.compile(r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$")
_TOKEN_BAD_RE = re.compile(r"[\s;|&`]|\$\(")
_HOOK_OUTPUT_RE = re.compile(r"^json:[A-Za-z_][A-Za-z0-9_]*$")
_HOOK_CWD_RE = re.compile(r"^\.\.(/\.\.)*$")
HOOK_IDS = ("ethos-inject", "session-record")


class AdapterError(ValueError):
    """An adapter (or canonical source) outside the schema; names the field."""

    def __init__(self, source, field, reason):
        self.source = source
        self.field = field
        super().__init__("%s: %s: %s" % (source, field, reason))


class AdapterNotShipped(AdapterError):
    """A detect name with no ``harness/<name>.yml`` yet: a SKIP, never a defect."""


class HarnessRetired(AdapterError):
    """A name in ``harness.RETIRED`` (REQ-739 ADR-2): refused with the entry's text, never
    read as unknown and never skipped, so it is no :class:`AdapterNotShipped`."""

    def __init__(self, name, message):
        self.message = message
        super().__init__("harness/%s.yml" % name, "name", message)

    def __str__(self):
        return self.message


# --------------------------------------------------------------------------
# Locations (LESSON-397: toolkit assets from the script, never from cwd)
# --------------------------------------------------------------------------
def toolkit_dir():
    """The toolkit root this module runs from (``toolkit_root``, REQ-669)."""
    import toolkit_root
    return toolkit_root.toolkit_root()


def adapters_dir(toolkit=None):
    return os.path.join(toolkit or toolkit_dir(), "harness")


def detect_table():
    """``{name: (binaries...)}`` from ``adlc harness detect``'s own table."""
    import harness
    return {name: binaries for name, binaries, _mount in harness.HARNESSES}


def shipped_adapter_paths(toolkit=None):
    """``harness/<name>.yml`` for each detect name that has one, in detect order."""
    out = []
    table = detect_table()
    for name in table:
        path = os.path.join(adapters_dir(toolkit), name + ".yml")
        if os.path.isfile(path):
            out.append(path)
    return out


def resolve_adapter(name, adapter_path=None, toolkit=None):
    """Load ``name``'s adapter: ``adapter_path`` when given, else ``harness/<name>.yml``.

    Without ``adapter_path`` the name must be one ``adlc harness detect`` knows: a
    test-only adapter is reachable through the explicit path alone (BR-1). A retired name
    raises :class:`HarnessRetired` first, whichever way it was asked for (REQ-739 ADR-2).
    """
    import harness
    retired = harness.retired_message(name)
    if retired:
        raise HarnessRetired(name, retired)
    if adapter_path:
        adapter = load_adapter(adapter_path, toolkit=toolkit)
        if name and adapter["name"] != name:
            raise AdapterError(adapter_path, "name",
                               "--harness %s names a different adapter (%s)"
                               % (name, adapter["name"]))
        return adapter
    table = detect_table()
    if name not in table:
        raise AdapterError("harness/%s.yml" % name, "name",
                           "unknown harness %r (known: %s); a test-only adapter loads only "
                           "with --adapter-path <file>" % (name, ", ".join(table)))
    path = os.path.join(adapters_dir(toolkit), name + ".yml")
    if not os.path.isfile(path):
        raise AdapterNotShipped("harness/%s.yml" % name, "name",
                                "no adapter ships for %r yet (only %s)" % (
                               name, ", ".join(os.path.basename(p)[:-4]
                                               for p in shipped_adapter_paths(toolkit))))
    return load_adapter(path, toolkit=toolkit)


_model_family_cache = []


def model_families():
    """This toolkit's ``tools/delegate/model_family.py``, loaded by path on first use.

    The closed ``ModelFamily`` enum is defined there once (REQ-722). A path, not an
    import through ``_machine_config``, which may pull PyYAML, and not a ``sys.path``
    entry, which would shadow or be shadowed by whatever else the process imported:
    the doctor loads adapters on the system ``python3`` (LESSON-395). Raises
    ``OSError`` or ``ImportError`` when the file is missing or will not execute.
    """
    if _model_family_cache:
        return _model_family_cache[0]
    import importlib.util
    path = os.path.join(toolkit_dir(), "tools", "delegate", "model_family.py")
    spec = importlib.util.spec_from_file_location("model_family", path)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load %s" % path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _model_family_cache.append(module)
    return module


def model_family(adapter):
    """The ``model_family`` a loaded adapter declares, or ``unknown`` without one (REQ-722
    BR-3). Never read from the adapter's name: a harness can run more than one family."""
    return adapter.get("model_family") or model_families().UNKNOWN


def expand_user_path(path):
    """``$HOME``/``$ADLC_HOME`` expanded; never a literal home (BR-1)."""
    import adlc_home
    if path == "$ADLC_HOME" or path.startswith("$ADLC_HOME/"):
        return adlc_home.adlc_home() + path[len("$ADLC_HOME"):]
    if path == "$HOME" or path.startswith("$HOME/"):
        home = os.environ.get("HOME") or os.path.expanduser("~")
        return home.rstrip("/") + path[len("$HOME"):]
    raise ValueError("user path %r is not under $HOME or $ADLC_HOME" % path)


def agent_tools(agents_dir):
    """Every tool any ``agents/*.md`` ``tools:`` line names."""
    tools = set()
    if not os.path.isdir(agents_dir):
        return tools
    for fn in sorted(os.listdir(agents_dir)):
        if not fn.endswith(".md"):
            continue
        fm = read_frontmatter(os.path.join(agents_dir, fn))
        if "tools" in fm:
            tools.update(t.strip() for t in fm["tools"].split(",") if t.strip())
    return tools


def read_frontmatter(path):
    """The flat ``key: value`` frontmatter of an agent file (first ``---`` block)."""
    out = {}
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    if not lines or lines[0].strip() != "---":
        return out
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line and not line.startswith(" "):
            k, _, v = line.partition(":")
            out[k.strip()] = v.strip()
    return out


# --------------------------------------------------------------------------
# Schema helpers
# --------------------------------------------------------------------------
def _need_map(src, field, value):
    if not isinstance(value, dict):
        raise AdapterError(src, field, "must be a mapping")
    return value


def _need_list(src, field, value):
    if not isinstance(value, list):
        raise AdapterError(src, field, "must be a list")
    return value


def _need_str(src, field, value):
    if not isinstance(value, str) or not value:
        raise AdapterError(src, field, "must be a non-empty string")
    return value


def _enum(src, field, value, allowed):
    if value not in allowed:
        raise AdapterError(src, field, "%r is not one of %s" % (value, ", ".join(
            str(a) for a in allowed)))
    return value


def _project_path(src, field, value):
    ppath = _need_str(src, field, value)
    if ppath.startswith("/") or ppath.startswith("~") or "$" in ppath or \
            ".." in ppath.split("/"):
        raise AdapterError(src, field, "%r must be repo-relative" % ppath)
    return ppath


def _need_schema(src, field, version, need):
    if version < need:
        raise AdapterError(src, field, "needs schema_version %d (this adapter declares %d)"
                           % (need, version))


def _need_schema_2(src, field, version):
    _need_schema(src, field, version, 2)


def _need_schema_3(src, field, version):
    _need_schema(src, field, version, 3)


def _need_schema_4(src, field, version):
    _need_schema(src, field, version, 4)


def _model_family(src, value):
    """``model_family``: exactly one member of the closed enum, at any schema version. A
    model name (``gpt-5``), a case variant or a padded string is refused, never folded
    (REQ-722 BR-2). An enum that cannot be loaded refuses the adapter too."""
    try:
        families = model_families()
    except (OSError, ImportError) as exc:
        raise AdapterError(src, "model_family", "the toolkit's tools/delegate/model_family.py "
                           "could not be loaded (%s)" % exc.__class__.__name__)
    try:
        return families.parse_family(value)
    except ValueError as exc:
        raise AdapterError(src, "model_family", "%r is %s" % (value, exc))


def _hook_output_envelope(src, data):
    """Each envelope wraps a hook's ``--context-key`` JSON: valid JSON around one ``%s``,
    with no quote the rendered shell line could not hold."""
    outputs = data.get("hook_output", {})
    for hook, envelope in _need_map(src, "hook_output_envelope",
                                    data["hook_output_envelope"]).items():
        field = "hook_output_envelope." + hook
        _enum(src, field, hook, HOOK_IDS)
        _need_str(src, field, envelope)
        if hook not in outputs:
            raise AdapterError(src, field, "wraps hook_output, which has no %s entry" % hook)
        if envelope.count("%") != 1 or "%s" not in envelope or "'" in envelope:
            raise AdapterError(src, field, "must hold one %s, no other %, and no single quote")
        try:
            json.loads(envelope % "{}")
        except ValueError as exc:
            raise AdapterError(src, field, "is not JSON around %%s: %s" % exc)


def _holds_tokens(argv, tokens):
    """Whether ``tokens`` is a contiguous run of ``argv``."""
    n = len(tokens)
    return any(list(argv[i:i + n]) == list(tokens) for i in range(len(argv) - n + 1))


def _user_path(path):
    return path.startswith(_USER_PATH_PREFIXES) and ".." not in path.split("/")


def _exec_forms(src, block, data):
    """The render forms (REQ-662 ADR-1, ADR-22): the two ``settings`` keys paired, the keys
    each form reads, and the deny capability a rendered deny needs."""
    _enum(src, "exec.allow_render", block["allow_render"], ALLOW_RENDERS)
    _enum(src, "exec.deny_render", block["deny_render"], EXEC_DENY_RENDERS)
    # Paired before the form table, so a block that pairs them wrong is told that, naming both
    # keys, rather than which key the other form would need.
    allow, deny = block["allow_render"], block["deny_render"]
    if allow == "settings" and deny != "settings":
        raise AdapterError(src, "exec.allow_render", "settings needs deny_render: settings, and "
                           "this block declares deny_render: %s: one settings document holds "
                           "both tiers, and a deny tier rendered elsewhere is one the harness "
                           "reading that document may never read (REQ-662 ADR-22)" % deny)
    if deny == "settings" and allow != "settings":
        raise AdapterError(src, "exec.deny_render", "settings needs allow_render: settings, and "
                           "this block declares allow_render: %s: the deny tier is written to "
                           "the settings document only beside the allow tier (REQ-662 ADR-22)"
                           % allow)
    for key, forms in _EXEC_FORM_KEYS.items():
        applies = [(axis, value, required) for (axis, value), required in forms
                   if block[axis] == value]
        if not applies:
            if key in block:
                raise AdapterError(src, "exec." + key, "is read only with %s, and this block "
                                   "declares %s (REQ-662 ADR-1, ADR-22)" % (
                                       " or ".join("%s: %s" % form for form, _req in forms),
                                       ", ".join(sorted({"%s: %s" % (axis, block[axis])
                                                         for (axis, _v), _req in forms}))))
            continue
        for axis, value, required in applies:
            if required and key not in block:
                raise AdapterError(src, "exec." + key, "is required with %s: %s"
                                   % (axis, value))
    caps = data.get("capabilities")
    if block["deny_render"] != "none" and not (isinstance(caps, dict)
                                               and caps.get("deny") == "yes"):
        raise AdapterError(src, "exec.deny_render", "%s needs capabilities.deny: yes; a harness "
                           "that cannot deny declares none" % block["deny_render"])
    if allow == "settings":
        _exec_settings_form(src, block)


#: The placeholder that names the engine's run-dir settings document on the argv.
_SETTINGS_TOKEN = "{settings}"


def _exec_settings_form(src, block):
    """``allow_render: settings`` (REQ-662 ADR-22): the tiers reach the harness only in the
    engine's settings document, so the block must say where in it each tier goes and how the
    argv names it. ``settings_keys`` names ``allow``, and ``deny`` when ``deny_render:
    settings``, each a non-empty key path, neither inside the other; ``config_isolation`` holds
    ``{settings}`` as one whole token. Without either the rules would be written and never read
    (LESSON-946: a guard whose input never arrives guards nothing). A ``user_policy_file`` other
    than ``none`` is refused with the rest of that key's rules."""
    keys = _need_map(src, "exec.settings_keys", block["settings_keys"])
    tiers = ("allow", "deny") if block["deny_render"] == "settings" else ("allow",)
    paths = {}
    for tier in tiers:
        field = "exec.settings_keys." + tier
        if tier not in keys:
            raise AdapterError(src, field, "is required with allow_render: settings: it is where "
                               "the settings document holds the %s tier, and without it the "
                               "tier is never written where the harness reads it (REQ-662 "
                               "ADR-22)" % tier)
        path = keys[tier]
        if not isinstance(path, list) or not path or \
                not all(isinstance(part, str) and part for part in path):
            raise AdapterError(src, field, "must be a non-empty key path, a list of non-empty "
                               "strings such as [permissions, %s]" % tier)
        paths[tier] = path
    if len(paths) == 2:
        short, long_ = sorted(paths.values(), key=len)
        if long_[:len(short)] == short:
            raise AdapterError(src, "exec.settings_keys.deny", "%r and settings_keys.allow %r "
                               "are the same key path or one holds the other: each tier needs a "
                               "place of its own in the settings document"
                               % (paths["deny"], paths["allow"]))
    if "config_isolation" not in block:
        raise AdapterError(src, "exec.config_isolation", "is required with allow_render: "
                           "settings: it names the settings document on the argv as %s, and "
                           "without it the rules are written and never read (REQ-662 ADR-22)"
                           % _SETTINGS_TOKEN)
    tokens = _need_list(src, "exec.config_isolation", block["config_isolation"])
    if _SETTINGS_TOKEN not in tokens:
        raise AdapterError(src, "exec.config_isolation", "holds no %s as one whole token: with "
                           "allow_render: settings it is the only way the argv names the "
                           "settings document, so the rules would be written and never read "
                           "(REQ-662 ADR-22)" % _SETTINGS_TOKEN)


def _exec_settings_values(src, block):
    """``settings_values`` (REQ-662 ADR-32): top-level keys of the engine's settings document,
    each set to ``true``, ``false``, an integer or a plain string, written there before the
    tiers. It is read only under ``allow_render: settings`` (:data:`_EXEC_FORM_KEYS`). A list or
    map value is refused, and so is a string a YAML reader would type as null, a boolean or a
    number (:data:`_SETTINGS_VALUE_UNTYPED_RE`), because the subset keeps it a string. A key that
    is the first segment of a ``settings_keys`` path, or ``hooks``, is refused: the key would
    carry rules or hooks, not pin a value. A key the block's ``bypass_config_keys`` does not
    list by name for a user file is refused too, so every value the engine sets for a session
    is one the bypass scan refuses at user level: a pin, never a widening. Only a file's list of
    dotted-key names counts there; a path-keyed map (ADR-18) names a map of paths, not a key the
    scan refuses at the top level, so it pins nothing. Each refusal names the key."""
    if "settings_values" not in block:
        return
    field = "exec.settings_values"
    values = _need_map(src, field, block["settings_values"])
    if not values:
        raise AdapterError(src, field, "must not be empty: omit the key instead")
    rules = {path[0] for path in (block.get("settings_keys") or {}).values()
             if isinstance(path, list) and path}
    pinned = set()
    for path, names in block["bypass_config_keys"].items():
        if _user_path(path) and isinstance(names, list) and \
                all(isinstance(name, str) for name in names):
            pinned.update(names)
    for key, value in values.items():
        at = "%s.%s" % (field, key)
        if isinstance(value, (dict, list)):
            raise AdapterError(src, at, "must be a scalar (true, false, an integer or a plain "
                               "string): a value is pinned whole, never a structure")
        if isinstance(value, str) and _SETTINGS_VALUE_UNTYPED_RE.match(value):
            raise AdapterError(src, at, "%r reads as null, a boolean or a number to a YAML "
                               "reader, and this loader keeps it a string, so the settings "
                               "document would carry the string %s: spell true, false, an "
                               "integer or a plain string (REQ-662 ADR-32)"
                               % (value, json.dumps(value)))
        if key in rules:
            raise AdapterError(src, at, "%r is the first segment of a settings_keys path, where "
                               "the tiers are written: a value there would carry rules, not pin "
                               "a setting (REQ-662 ADR-32)" % key)
        if key in SETTINGS_VALUES_REFUSED:
            raise AdapterError(src, at, "%r is where the harness reads hooks: a value there "
                               "would run them, not pin a setting (REQ-662 ADR-32)" % key)
        if key not in pinned:
            raise AdapterError(src, at, "%r is not among this block's bypass_config_keys for a "
                               "user settings file, so the bypass scan would not refuse it at "
                               "user level: settings_values pins only a key the scan refuses, "
                               "never widens one (REQ-662 ADR-32)" % key)


def _exec_working_copy(src, block, data):
    """``working_copy: {strategy}`` (REQ-662 BR-9). ``worktree`` needs the top-level record
    that the sandbox reaches the common git dir; the probe that backs it is ``exec_verify``'s."""
    wc = block["working_copy"]
    if not isinstance(wc, dict):
        raise AdapterError(src, "exec.working_copy", "must be a mapping {strategy: ...} at "
                           "exec_schema_version %d" % EXEC_SCHEMA_VERSION)
    _unknown(src, "exec.working_copy.", wc, {"strategy"})
    strategy = _enum(src, "exec.working_copy.strategy", wc.get("strategy"), EXEC_WORKING_COPIES)
    reach = data.get("sandbox_can_reach_common_gitdir")
    if strategy == "worktree" and reach != "true":
        raise AdapterError(src, "exec.working_copy.strategy", "worktree needs the top-level "
                           "sandbox_can_reach_common_gitdir: true (this adapter says %r); "
                           "declare clone or orchestrator-git (REQ-662 BR-9)" % (reach,))


def _exec_trust_grant(src, block, data):
    """``trust_grant`` (REQ-662 BR-5). ``user-config-entry`` appends a TOML
    ``[projects."<path>"]`` table to ``paths.config.user``, so an adapter that declares no user
    config has no file to write and is refused here, when it loads, not first at a pre-flight.
    The entry's spelling is known only for a config format the registry marks
    ``trust_entry``, so a user config in any other format is refused here too rather than have
    that table appended to it. The format looked up is ``formats.config``, the one an adapter
    declares for its config surface: this assumes the user config has the project config's
    format."""
    grant = _enum(src, "exec.trust_grant", block["trust_grant"], TRUST_MECHANISMS)
    if grant != "user-config-entry":
        return
    config = (data.get("paths") or {}).get("config") or {}
    if not isinstance(config.get("user"), str) or not config.get("user"):
        raise AdapterError(src, "exec.trust_grant", "user-config-entry writes the user config "
                           "paths.config.user, and this adapter declares none; declare it, or "
                           "trust_grant: none (REQ-662 BR-5)")
    fmt = (data.get("formats") or {}).get("config")
    if not (FORMATS.get(fmt) or {}).get("trust_entry"):
        known = ", ".join(sorted(n for n, f in FORMATS.items() if f.get("trust_entry")))
        raise AdapterError(src, "exec.trust_grant", "user-config-entry appends a TOML "
                           "[projects.\"<path>\"] table to paths.config.user, an entry spelled "
                           "for %s; this adapter's user config is %s, for which the entry's "
                           "spelling is not known yet (REQ-662 BR-5)"
                           % (known, fmt or "a file with no declared format"))


def _exec_probes(src, block, verification):
    """``probes``: a cache of the result file's rows, read only under ``verification: probes``
    and never a verdict of its own (REQ-662 BR-11)."""
    if verification == "recorded":
        if "probes" in block:
            raise AdapterError(src, "exec.probes", "is read only with verification: probes; a "
                               "recorded block stands on its recorded evidence (REQ-662 BR-1)")
        return
    if "probes" not in block:
        raise AdapterError(src, "exec.probes", "is required with verification: probes")
    records = _need_list(src, "exec.probes", block["probes"])
    if not records:
        raise AdapterError(src, "exec.probes", "must not be empty with verification: probes")
    seen = set()
    for i, rec in enumerate(records):
        field = "exec.probes[%d]" % i
        _need_map(src, field, rec)
        _unknown(src, field + ".", rec, {"id", "ran_at", "harness_version", "status"})
        for key in ("id", "ran_at", "harness_version"):
            _need_str(src, "%s.%s" % (field, key), rec.get(key))
        _enum(src, field + ".status", rec.get("status"), PROBE_STATUSES)
        if rec["id"] in seen:
            raise AdapterError(src, field + ".id", "%r is listed twice" % rec["id"])
        seen.add(rec["id"])


def sandboxes_unmatched(data):
    """Whether the harness ``data`` (a loaded adapter) runs a command no rule matches inside a
    sandbox (``capabilities.unmatched_default: sandbox``), so an allow there is an exit from it
    (LESSON-887). The one copy of the question: the render, the verdict, the prompt and the
    engine ask it here (REQ-726 Phase 5)."""
    caps = data.get("capabilities") if isinstance(data, dict) else None
    return isinstance(caps, dict) and caps.get("unmatched_default") == "sandbox"


def version_lookup(data):
    """How every reader looks the harness's version up (REQ-662 ADR-12): ``{argv, env}``, the
    tokens after the binary and the variables set for that one call, from the top-level
    ``version_lookup`` of the loaded adapter ``data``, else :data:`VERSION_LOOKUP_DEFAULT`.
    A fresh copy each call, so a caller's change reaches no other."""
    spec = data.get("version_lookup") if isinstance(data, dict) else None
    if not isinstance(spec, dict):
        spec = VERSION_LOOKUP_DEFAULT
    return {"argv": list(spec.get("argv") or VERSION_LOOKUP_DEFAULT["argv"]),
            "env": dict(spec.get("env") or {})}


def _exec_of(data):
    block = data.get("exec") if isinstance(data, dict) else None
    return block if isinstance(block, dict) else {}


def fence_runner_env(data):
    """``exec.fence_runner_env`` of the loaded adapter ``data`` (REQ-662 ADR-14):
    :data:`FENCE_RUNNER_ENV_DEFAULT` where the block does not declare it."""
    return _exec_of(data).get("fence_runner_env", FENCE_RUNNER_ENV_DEFAULT)


def fence_runner_launcher(data):
    """``exec.fence_runner_launcher`` of the loaded adapter ``data``:
    :data:`FENCE_RUNNER_LAUNCHER_DEFAULT` where the block does not declare it."""
    return _exec_of(data).get("fence_runner_launcher", FENCE_RUNNER_LAUNCHER_DEFAULT)


def denial_continues(data):
    """Whether the harness carries on after a denial (``exec.denial_continues``, REQ-662
    ADR-16): False where the block does not declare it."""
    return _exec_of(data).get("denial_continues", DENIAL_CONTINUES_DEFAULT) == "true"


def close_out(data):
    """``exec.close_out`` of the loaded adapter ``data`` (REQ-662 ADR-32): ``resume`` or
    ``launch``, :data:`CLOSE_OUT_DEFAULT` where the block does not declare it."""
    return _exec_of(data).get("close_out", CLOSE_OUT_DEFAULT)


def settings_value(value):
    """One ``exec.settings_values`` value as the settings document holds it (REQ-662 ADR-32).
    The YAML subset keeps ``true`` and ``false`` as strings and the schema decides (see
    ``shell_timeout_s.verified``): here they are JSON booleans, an integer a number, and a plain
    string a string. The loader admits nothing else: no null and no float, which the subset
    would keep as strings (:data:`_SETTINGS_VALUE_UNTYPED_RE`)."""
    if value in BOOLEANS:
        return value == "true"
    return value


def settings_values(data):
    """``exec.settings_values`` of the loaded adapter ``data``, each value as the engine writes
    it into its settings document (:func:`settings_value`): ``{}`` where the block declares
    none."""
    return {key: settings_value(value)
            for key, value in (_exec_of(data).get("settings_values") or {}).items()}


def engine_env(name):
    """Whether the engine sets the variable ``name`` in a launch's child itself
    (:data:`ENGINE_ENV`), so no adapter's ``env_set`` may name it."""
    return isinstance(name, str) and any(
        name.startswith(entry) if entry.endswith("_") else name == entry
        for entry in ENGINE_ENV)


def _sandboxing_only(src, field, data, what):
    """Refuse ``field`` unless the harness sandboxes what no rule matches (REQ-726 ADR-3)."""
    caps = data.get("capabilities")
    default = caps.get("unmatched_default") if isinstance(caps, dict) else None
    if not sandboxes_unmatched(data):
        raise AdapterError(src, field, "is read only where capabilities.unmatched_default is "
                           "sandbox, and this adapter declares %r: %s (REQ-726 ADR-3)"
                           % (default, what))


def _writable_root(src, field, root):
    """One ``sandbox_write.roots`` template (REQ-726 ADR-1, BR-5): ``{admin}/…`` or
    ``{common}/…``, a fixed first segment that is none of :data:`NEVER_WRITABLE`, no ``..``,
    no placeholder but ``{admin}``, ``{common}`` and ``{branch}``, and, last, one of ADR-1's
    thirteen templates (``sandbox_roots.COMMIT_ROOT_TEMPLATES``): the declaration chooses which
    of them the engine renders, never a path outside them."""
    root = _need_str(src, field, root)
    if _ROOT_UNSAFE_RE.search(root):
        raise AdapterError(src, field, "%r holds a quote, a backslash or a control character"
                           % root)
    if not root.startswith(ROOT_PREFIXES):
        raise AdapterError(src, field, "%r must start with {admin}/ or {common}/: a root names "
                           "a path under the working copy's administrative or common git "
                           "directory" % root)
    for name in _ROOT_PLACEHOLDER_RE.findall(root):
        if name not in ROOT_PLACEHOLDERS:
            raise AdapterError(src, field, "%r holds the placeholder %s; the only ones are "
                               "{admin}, {common} and {branch}" % (root, name))
    if "{" in _ROOT_PLACEHOLDER_RE.sub("", root) or "}" in _ROOT_PLACEHOLDER_RE.sub("", root):
        raise AdapterError(src, field, "%r holds a brace that opens or closes no placeholder"
                           % root)
    top, rest = root.split("/", 1)
    if "{admin}" in rest or "{common}" in rest:
        raise AdapterError(src, field, "%r names {admin} or {common} after %s/" % (root, top))
    segments = rest.split("/")
    if ".." in segments:
        raise AdapterError(src, field, "%r holds `..`" % root)
    if rest == "":
        raise AdapterError(src, field, "%r names the whole %s directory, which holds what BR-5 "
                           "never makes writable" % (root, top))
    if any(seg in ("", ".") for seg in segments):
        raise AdapterError(src, field, "%r has an empty or `.` segment" % root)
    first = segments[0]
    if "{branch}" in first:
        raise AdapterError(src, field, "%r: its first segment under %s/ must be a fixed name, "
                           "because {branch} there could name any path" % (root, top))
    bare = first[:-len(".lock")] if first.lower().endswith(".lock") else first
    if bare.lower() in NEVER_WRITABLE:
        raise AdapterError(src, field, "%r names %s, which is never writable from inside the "
                           "sandbox (REQ-726 BR-5)" % (root, first))
    if root not in sandbox_roots.COMMIT_ROOT_TEMPLATES:
        # An allowlist, not the denylist above alone: `{common}/index`, `{common}/HEAD`,
        # `{common}/refs`, `{common}/objects/info/alternates` and the like pass every check
        # above and open what BR-5 never makes writable (REQ-726 Phase 5).
        raise AdapterError(src, field, "%r is not one of ADR-1's thirteen commit roots "
                           "(sandbox_roots.COMMIT_ROOT_TEMPLATES): a writable root names only "
                           "a path a commit of the working copy was measured to write (REQ-726 "
                           "ADR-1, BR-5)" % root)
    return root


def _exec_sandbox_write(src, block, data):
    """``sandbox_write: {mechanism, roots, probe}`` (REQ-726 ADR-1, ADR-3, BR-5, BR-7). Read
    only on a sandboxing adapter, and only as a declaration that cites a passing row of its
    probe at ``exec.harness_version`` in ``exec.probes``. A ``verification: recorded`` block
    cites no row, so its exemption from the probe gate does not reach this key. ``exec_verify``
    recomputes the cited row from the result file, as it does every probe row."""
    if "sandbox_write" not in block:
        return
    field = "exec.sandbox_write"
    _sandboxing_only(src, field, data, "a harness that runs an unmatched command outside any "
                     "sandbox has nothing to commit inside")
    spec = _need_map(src, field, block["sandbox_write"])
    _unknown(src, field + ".", spec, {"mechanism", "roots", "probe"})
    for key in ("mechanism", "roots", "probe"):
        if key not in spec:
            raise AdapterError(src, "%s.%s" % (field, key), "is required")
    _enum(src, field + ".mechanism", spec["mechanism"], SANDBOX_WRITE_MECHANISMS)
    roots = _need_list(src, field + ".roots", spec["roots"])
    if not roots:
        raise AdapterError(src, field + ".roots", "must not be empty")
    seen = set()
    for i, root in enumerate(roots):
        rfield = "%s.roots[%d]" % (field, i)
        _writable_root(src, rfield, root)
        if root in seen:
            raise AdapterError(src, rfield, "%r is listed twice" % root)
        seen.add(root)
    probe = _enum(src, field + ".probe", spec["probe"], SANDBOX_WRITE_PROBES)
    if block.get("verification") != "probes":
        raise AdapterError(src, field + ".probe", "stands on a row exec.probes cites, and a "
                           "verification: %s block cites none (REQ-726 BR-7)"
                           % block.get("verification"))
    rows = [r for r in block.get("probes") or [] if isinstance(r, dict) and r.get("id") == probe]
    if not rows:
        raise AdapterError(src, field + ".probe", "%s is not cited in exec.probes: the "
                           "declaration stands on a passing result cited at "
                           "exec.harness_version (REQ-726 BR-7)" % probe)
    if rows[0].get("status") != "pass":
        raise AdapterError(src, field + ".probe", "exec.probes cites %s reading %r, and the "
                           "declaration stands on a passing result (REQ-726 BR-7)"
                           % (probe, rows[0].get("status")))
    if rows[0].get("harness_version") != block.get("harness_version"):
        raise AdapterError(src, field + ".probe", "exec.probes cites %s under harness_version "
                           "%r, and exec.harness_version declares %r: a result from another "
                           "version is no evidence for this one (REQ-726 BR-7)"
                           % (probe, rows[0].get("harness_version"),
                              block.get("harness_version")))


#: ``exec.session_record``'s keys under ``format: json-first-line``, every one required
#: (REQ-738 BR-1): where a harness files a session's record, and which field of its first line
#: names the version that created it. ``format`` itself is optional and defaults to
#: ``json-first-line``; ``log-lines`` has keys of its own (``session_record.LOG_LINES_KEYS``,
#: REQ-662 ADR-25).
SESSION_RECORD_KEYS = session_record.KEYS
_SESSION_DIRS_RE = re.compile(r"^%[Ymd](/?%[Ymd])*$")
_SESSION_NAME_RE = re.compile(r"^[A-Za-z0-9_.*{}/-]+$")


def _home_path(src, field, root):
    """``root`` is a path under ``$HOME/``, with no empty, ``.`` or ``..`` segment and no other
    variable: where a harness files what a session writes (REQ-738 BR-1, REQ-662 ADR-24)."""
    rest = root[len("$HOME/"):]
    if not root.startswith("$HOME/") or not rest or "$" in rest \
            or {"", ".", ".."} & set(rest.split("/")):
        raise AdapterError(src, field, "%r must be a path under $HOME/, with no `..` and no "
                           "other variable" % root)


def _exec_session_record(src, block):
    """``session_record: {root, dirs, name, record_type, id_key, version_key, reported_as}``
    (REQ-738 BR-1). Optional: an adapter without it launches and is judged as before. With it,
    the engine reads the version from each launch's own record after the launch, and a record
    is looked for only under ``root``, in the dated directory ``dirs`` names (``root`` itself
    when ``dirs`` is empty), by the file name ``name`` gives the launch's session id: no other
    file is ever opened for it. ``name`` may hold one ``/`` when ``{session_id}`` is in the
    part before it: the harness files each session in a directory of its own (REQ-662
    ADR-12).

    ``format`` (REQ-662 ADR-25) is ``json-first-line``, the default and the rules above, or
    ``log-lines``, whose own keys and rules are ``session_record.validate``'s: the record is a
    log file under ``root`` itself, bound by its content. ``root``, ``dirs`` and
    ``reported_as`` read the same under both."""
    if "session_record" not in block:
        return
    field = "exec.session_record"
    spec = _need_map(src, field, block["session_record"])
    fmt = _enum(src, field + ".format", spec.get("format", session_record.FORMAT_DEFAULT),
                session_record.FORMATS)
    try:
        session_record.validate(spec, fmt)
    except session_record.SpecError as exc:
        raise AdapterError(src, "%s.%s" % (field, exc.key), exc.reason)
    _home_path(src, field + ".root", spec["root"])
    if spec["dirs"] and not _SESSION_DIRS_RE.match(spec["dirs"]):
        raise AdapterError(src, field + ".dirs", "%r must be empty or a strftime pattern of "
                           "%%Y, %%m, %%d and `/` only" % spec["dirs"])
    if fmt == session_record.JSON_FIRST_LINE:
        _json_first_line(src, field, spec)
    if spec["reported_as"].count("{version}") != 1 \
            or _ROOT_PLACEHOLDER_RE.search(spec["reported_as"].replace("{version}", "")):
        raise AdapterError(src, field + ".reported_as", "%r must hold {version} once and no "
                           "other placeholder" % spec["reported_as"])


def _json_first_line(src, field, spec):
    """The ``json-first-line`` rules of ``name``, ``record_type``, ``id_key`` and
    ``version_key`` (REQ-738 BR-1, REQ-662 ADR-12)."""
    name = spec["name"]
    stripped = name.replace("{session_id}", "")
    if not _SESSION_NAME_RE.match(name) or name.count("{session_id}") != 1 \
            or "{" in stripped or "}" in stripped or name.count("*") > 1:
        raise AdapterError(src, field + ".name", "%r must hold {session_id} once, at most one "
                           "`*`, at most one `/`, and otherwise letters, digits, `.`, `_` and "
                           "`-`" % name)
    segments = name.split("/")
    if len(segments) > 2:
        raise AdapterError(src, field + ".name", "%r holds %d `/`: a record is a file in the "
                           "dated directory or in one directory of its session's, never deeper "
                           "(REQ-662 ADR-12)" % (name, len(segments) - 1))
    if {"", ".", ".."} & set(segments):
        raise AdapterError(src, field + ".name", "%r has an empty, `.` or `..` segment" % name)
    if len(segments) == 2 and "{session_id}" not in segments[0]:
        raise AdapterError(src, field + ".name", "%r holds a `/` with {session_id} after it: "
                           "only a per-session directory, one whose name holds {session_id}, "
                           "may stand before the file name (REQ-662 ADR-12)" % name)
    if not _EVENT_TYPE_RE.match(spec["record_type"]):
        raise AdapterError(src, field + ".record_type", "%r is not a record type"
                           % spec["record_type"])
    for key in ("id_key", "version_key"):
        if not _KEY_PATH_RE.match(spec[key]):
            raise AdapterError(src, "%s.%s" % (field, key), "%r is not a dotted key path"
                               % spec[key])


def _routine_commands(src, field, toolkit):
    """Every routine-tier command of ``templates/permissions.yml``, as argv tuples."""
    try:
        perms = load_permissions(permissions_path(toolkit))
    except (AdapterError, OSError) as exc:
        raise AdapterError(src, field, "is checked against templates/permissions.yml's routine "
                           "tier, which could not be read: %s" % exc)
    return {tuple(cmd) for entry in perms["entries"] if entry["tier"] == "routine"
            for cmd in entry["commands"]}


def _exec_exits(src, block, data, toolkit):
    """``exits: [{command, reason}]`` (REQ-726 ADR-3, BR-8): the routine commands that leave
    the sandbox under an allow. Each ``command`` is a routine-tier command of
    ``templates/permissions.yml`` as written there, so the list removes allows and adds none,
    and each ``reason`` is one of :data:`EXIT_REASONS`. The fence runner is not on it:
    ``fence_runner`` is its own key."""
    if "exits" not in block:
        return
    field = "exec.exits"
    _sandboxing_only(src, field, data, "an allow leaves a sandbox only where there is one")
    entries = _need_list(src, field, block["exits"])
    routine = _routine_commands(src, field, toolkit) if entries else set()
    seen = set()
    for i, entry in enumerate(entries):
        efield = "%s[%d]" % (field, i)
        _need_map(src, efield, entry)
        _unknown(src, efield + ".", entry, {"command", "reason"})
        if "command" not in entry:
            raise AdapterError(src, efield + ".command", "is required")
        command = tuple(_token_list(src, efield + ".command", entry["command"]))
        if "reason" not in entry:
            raise AdapterError(src, efield + ".reason", "is required: every exit says why it "
                               "leaves the sandbox, %s (REQ-726 BR-8)" % " or ".join(EXIT_REASONS))
        _enum(src, efield + ".reason", entry["reason"], EXIT_REASONS)
        if command not in routine:
            raise AdapterError(src, efield + ".command", "%s is not a routine-tier command of "
                               "templates/permissions.yml: an exit is an allow the exec render "
                               "gives today, and the list adds none (REQ-726 BR-8)"
                               % json.dumps(list(command)))
        if command in seen:
            raise AdapterError(src, efield + ".command", "%s is listed twice"
                               % json.dumps(list(command)))
        seen.add(command)


def _env_map(src, field, value):
    """A map of variable name to literal string value (REQ-662 ADR-12), as ``exec.env_set`` and
    the top-level ``version_lookup.env`` spell it: each name matches ``^[A-Z][A-Z0-9_]*$`` and
    does not start with :data:`ENGINE_ENV_PREFIX`, which the engine's own variables hold, and
    each value is a string (a number or a boolean is quoted)."""
    spec = _need_map(src, field, value)
    for name, val in spec.items():
        nfield = "%s.%s" % (field, name)
        if not isinstance(name, str) or not _ENV_NAME_RE.match(name):
            raise AdapterError(src, nfield, "%r is not a variable name (^[A-Z][A-Z0-9_]*$)"
                               % (name,))
        if name.startswith(ENGINE_ENV_PREFIX):
            raise AdapterError(src, nfield, "starts %s, the prefix of the engine's own "
                               "variables, which no adapter sets (REQ-662 ADR-12)"
                               % ENGINE_ENV_PREFIX)
        if not isinstance(val, str):
            raise AdapterError(src, nfield, "must be a string, and %r is not one: quote it"
                               % (val,))
    return spec


def _exec_env(src, block, data):
    """``env_set`` and ``forbidden_env`` (REQ-662 ADR-12). ``env_set`` is what the engine sets
    in the child, so none of its names is also passed through or an auth variable.
    ``forbidden_env`` names the variables that bypass or redirect the adapter's rules, and none
    of them is in ``env_passthrough``, ``auth_env``, ``env_set`` or the top-level
    ``version_lookup.env``: the passthrough contract already drops an unlisted variable, and
    this keeps a later edit from listing one. Nor does ``env_set`` name a variable the engine
    sets itself (:data:`ENGINE_ENV`): the engine's value replaces it in one launch mode and
    not in another, so the adapter's would reach the child only sometimes."""
    lists = [("env_passthrough", list(block["env_passthrough"])),
             ("auth_env", list(block.get("auth_env", [])))]
    env_set = _env_map(src, "exec.env_set", block["env_set"]) if "env_set" in block else {}
    for name in env_set:
        if engine_env(name):
            raise AdapterError(src, "exec.env_set." + name, "is a variable the engine sets in "
                               "every launch's child itself (one of %s, a name ending `_` "
                               "standing for each it starts), so no adapter sets it (REQ-662 "
                               "ADR-12)" % ", ".join(ENGINE_ENV))
        for key, names in lists:
            if name in names:
                raise AdapterError(src, "exec.env_set." + name, "is also in exec.%s: the engine "
                                   "sets a variable or passes it through, never both (REQ-662 "
                                   "ADR-12)" % key)
    if "forbidden_env" not in block:
        return
    forbidden = _need_list(src, "exec.forbidden_env", block["forbidden_env"])
    for i, name in enumerate(forbidden):
        ifield = "exec.forbidden_env[%d]" % i
        if not isinstance(name, str) or not _ENV_NAME_RE.match(name):
            raise AdapterError(src, ifield, "%r is not a variable name (^[A-Z][A-Z0-9_]*$)"
                               % (name,))
        if name in forbidden[:i]:
            raise AdapterError(src, ifield, "%r is listed twice" % name)
        if engine_env(name):
            raise AdapterError(src, ifield, "%s is a variable the engine sets in every launch's "
                               "child itself (one of %s, a name ending `_` standing for each "
                               "it starts), so forbidding it would contradict the launch "
                               "(REQ-662 ADR-12)" % (name, ", ".join(ENGINE_ENV)))
    where = [("exec.%s[%d]" % (key, i), name) for key, names in lists
             for i, name in enumerate(names)]
    where += [("exec.env_set." + name, name) for name in env_set]
    where += [("version_lookup.env." + name, name) for name in version_lookup(data)["env"]]
    for field, name in where:
        if name in forbidden:
            raise AdapterError(src, field, "%s is in exec.forbidden_env: it bypasses or "
                               "redirects the adapter's rules, so no launch is given it "
                               "(REQ-662 ADR-12)" % name)


def _exec_fence_runner_env(src, block, data):
    """``fence_runner_env: admitted | refused`` (REQ-662 ADR-14), ``refused`` when absent.
    ``admitted`` declares that the harness runs the fence runner with an environment the model
    set. It is refused where ``capabilities.unmatched_default`` is ``sandbox``: there the
    runner's allow is the exit from the sandbox, and its bindings are the boundary such an
    environment would skip (LESSON-887)."""
    if "fence_runner_env" not in block:
        return
    value = _enum(src, "exec.fence_runner_env", block["fence_runner_env"], FENCE_RUNNER_ENVS)
    if value == "admitted" and sandboxes_unmatched(data):
        raise AdapterError(src, "exec.fence_runner_env", "admitted is refused where "
                           "capabilities.unmatched_default is sandbox: there the fence runner's "
                           "allow is the exit from the sandbox, and a runner called with the "
                           "model's environment would skip the bindings that bound that exit "
                           "(REQ-662 ADR-14)")


def _exec_fence_runner_launcher(src, block, data):
    """``fence_runner_launcher: none | temp``, ``none`` when absent (copilot-exec-manual.md
    fact 3). ``temp`` launches the ``fence_runner`` the block must name. It is refused where
    ``capabilities.unmatched_default`` is ``sandbox``: such a sandbox writes the temp directory,
    so a sandboxed command could rewrite the launcher, and the runner's allow, the exit from
    the sandbox, would then run what it wrote outside it (LESSON-887)."""
    if "fence_runner_launcher" not in block:
        return
    field = "exec.fence_runner_launcher"
    value = _enum(src, field, block["fence_runner_launcher"], FENCE_RUNNER_LAUNCHERS)
    if value == "temp" and sandboxes_unmatched(data):
        raise AdapterError(src, field, "temp is refused where capabilities.unmatched_default "
                           "is sandbox: the sandbox writes the temp directory, so a sandboxed "
                           "command could rewrite the launcher that the runner's allow, the exit "
                           "from the sandbox, then runs outside it")


def _exec_trust_watch(src, block):
    """``trust_watch: {path, format, key}`` (REQ-662 ADR-15): the user config a harness trusted
    by a flag could write its own trust entry to, which the engine snapshots before a run and
    compares after it. Required under ``trust_grant: flag``, whose grant writes nothing, and
    refused under any other grant. ``path`` is absolute or starts ``$HOME/``; ``format`` is
    one of :data:`TRUST_WATCH_FORMATS`; ``key`` is the dotted key path of the trust list."""
    field = "exec.trust_watch"
    grant = block["trust_grant"]
    if grant != "flag":
        if "trust_watch" in block:
            raise AdapterError(src, field, "is read only with trust_grant: flag, and this block "
                               "declares %s (REQ-662 ADR-15)" % grant)
        return
    if "trust_watch" not in block:
        raise AdapterError(src, field, "is required with trust_grant: flag: that grant writes "
                           "nothing, so the engine watches the file the harness records trust "
                           "in (REQ-662 ADR-15)")
    spec = _need_map(src, field, block["trust_watch"])
    _unknown(src, field + ".", spec, set(TRUST_WATCH_KEYS))
    for key in TRUST_WATCH_KEYS:
        if key not in spec:
            raise AdapterError(src, "%s.%s" % (field, key), "is required")
    path = _need_str(src, field + ".path", spec["path"])
    rest = path[len("$HOME/"):] if path.startswith("$HOME/") else \
        path[1:] if path.startswith("/") else None
    if not rest or "$" in rest or {"", ".", ".."} & set(rest.split("/")):
        raise AdapterError(src, field + ".path", "%r must be an absolute path or start with "
                           "$HOME/, with no empty, `.` or `..` segment and no other variable"
                           % path)
    _enum(src, field + ".format", spec["format"], TRUST_WATCH_FORMATS)
    key = _need_str(src, field + ".key", spec["key"])
    if not _KEY_PATH_RE.match(key):
        raise AdapterError(src, field + ".key", "%r is not a dotted key path" % key)


def _exec_prompt(src, block):
    """``prompt_variant`` names the ``stdin-prompt`` variant the launch implements, and the
    adapter's own ``prompt_flag`` tokens decide which one that is: ``with-prompt-flag`` when
    ``launch`` holds them as a contiguous run, ``without-prompt-flag`` when it does not."""
    _enum(src, "exec.prompt_delivery", block["prompt_delivery"], PROMPT_DELIVERIES)
    flag = _need_list(src, "exec.prompt_flag", block["prompt_flag"])
    if not flag:
        raise AdapterError(src, "exec.prompt_flag", "must not be empty")
    for k, tok in enumerate(flag):
        _need_str(src, "exec.prompt_flag[%d]" % k, tok)
    variant = _enum(src, "exec.prompt_variant", block["prompt_variant"], PROMPT_VARIANTS)
    held = _holds_tokens(block["launch"], flag)
    if held != (variant == "with-prompt-flag"):
        raise AdapterError(src, "exec.prompt_variant", "%s disagrees with exec.launch, which %s "
                           "the prompt_flag tokens %s: the gate would read a stdin-prompt "
                           "variant the launch does not implement"
                           % (variant, "holds" if held else "lacks", json.dumps(flag)))


def _bypass_path_map(src, field, spec):
    """One path-keyed map of ``bypass_config_keys`` (REQ-662 ADR-18): ``{map, entry, covers}``.
    ``map`` names the file's map whose keys are paths, never split on dots; ``entry`` the key,
    under each path, whose non-empty value is an allow from outside the argv; ``covers`` which
    checked paths an entry applies to, ``ancestor`` (the path or one of its ancestors) or
    ``exact``."""
    _unknown(src, field + ".", spec, set(BYPASS_MAP_KEYS))
    for key in BYPASS_MAP_KEYS:
        if key not in spec:
            raise AdapterError(src, "%s.%s" % (field, key), "is required: a path-keyed map is "
                               "{map, entry, covers} (REQ-662 ADR-18)")
    _need_str(src, field + ".map", spec["map"])
    _need_str(src, field + ".entry", spec["entry"])
    _enum(src, field + ".covers", spec["covers"], BYPASS_COVERS)


def _exec_surfaces(src, block):
    """``config_surfaces`` and ``bypass_config_keys`` (REQ-662 BR-15, BR-16). Either may be
    empty only where ``config_isolation`` keeps the harness from reading config at all. A file's
    list of bypass keys is all dotted-key strings, or exactly one path-keyed map (ADR-18).
    Under ``allow_render: settings`` every block declares ``config_isolation``, to name the
    settings document (ADR-22), so there it is no sign that the harness reads no config."""
    isolated = bool(block.get("config_isolation")) and block["allow_render"] != "settings"
    surfaces = []
    for i, item in enumerate(_need_list(src, "exec.config_surfaces", block["config_surfaces"])):
        path = _project_path(src, "exec.config_surfaces[%d]" % i, item).rstrip("/")
        if path in surfaces:
            raise AdapterError(src, "exec.config_surfaces[%d]" % i, "%r is listed twice" % item)
        surfaces.append(path)
    if not surfaces and not isolated:
        raise AdapterError(src, "exec.config_surfaces", "must name every working-copy file or "
                           "directory the harness reads once the folder is trusted; it may be "
                           "empty only where config_isolation keeps the harness from reading "
                           "them")
    keys = _need_map(src, "exec.bypass_config_keys", block["bypass_config_keys"])
    for path, names in keys.items():
        field = "exec.bypass_config_keys." + path
        if not _user_path(path):
            _project_path(src, field, path)
            if not any(path == s or path.startswith(s + "/") for s in surfaces):
                raise AdapterError(src, field, "is neither a user path ($HOME/, $ADLC_HOME/) nor "
                                   "one of exec.config_surfaces or a file inside one")
        items = _need_list(src, field, names)
        if not items:
            raise AdapterError(src, field, "must not be empty")
        maps = sum(1 for item in items if isinstance(item, dict))
        if maps > 1:
            raise AdapterError(src, field, "lists %d path-keyed maps; a file's list is exactly "
                               "one {map, entry, covers} (REQ-662 ADR-18)" % maps)
        if maps and len(items) > 1:
            raise AdapterError(src, field, "mixes dotted keys with a path-keyed map; a file's "
                               "list is all dotted-key strings or exactly one {map, entry, "
                               "covers}, never both (REQ-662 ADR-18)")
        if maps:
            _bypass_path_map(src, field + "[0]", items[0])
            continue
        for k, name in enumerate(items):
            _need_str(src, "%s[%d]" % (field, k), name)
    if not keys and not isolated:
        raise AdapterError(src, "exec.bypass_config_keys", "must name, per config surface, the "
                           "keys that relax approval or sandboxing; it may be empty only where "
                           "config_isolation keeps the harness from reading its config")


#: A ``bypass_config_dirs`` pattern: a glob relative to its directory, matched case-folded
#: against each entry's path below it with ``/`` between components (``*`` crosses them).
_DIR_PATTERN_RE = re.compile(r"^[A-Za-z0-9_.*?\[\]!/-]+\Z")
#: A ``bypass_config_dirs`` value's map form (REQ-662 ADR-28): ``{match, depth}``, every key
#: required. ``match`` is the list form's patterns; ``depth`` how many levels below the
#: directory the walk descends, ``0`` listing its own entries only.
BYPASS_DIR_KEYS = ("match", "depth")
#: The deepest ``depth`` a map may name: ``exec_surfaces.DIR_WALK_DEPTH``, the walk the list
#: form keeps. That module imports this one, so the bound is restated here and a test holds the
#: two equal.
BYPASS_DIR_MAX_DEPTH = 4


def _exec_bypass_dirs(src, block):
    """``bypass_config_dirs`` (the verify findings, F3): optional, a map from a user directory
    (``$HOME/`` or ``$ADLC_HOME/``, no ``..``) to a non-empty list of glob patterns, each
    relative to it with no ``..`` segment, or to the map ``{match: [<pattern>...], depth: N}``
    whose ``match`` takes the list's rules and whose ``depth`` is a whole number from 0 to
    :data:`BYPASS_DIR_MAX_DEPTH` (REQ-662 ADR-28). The harness loads every file there in every
    repository, so an entry below it that matches a pattern refuses the run; an absent or
    empty directory passes, and one the engine cannot list refuses
    (``exec_surfaces.bypass_scan``). Working-copy directories are config surfaces instead."""
    if "bypass_config_dirs" not in block:
        return
    dirs = _need_map(src, "exec.bypass_config_dirs", block["bypass_config_dirs"])
    for path, patterns in dirs.items():
        field = "exec.bypass_config_dirs." + str(path)
        if not isinstance(path, str) or not _user_path(path) or \
                path.rstrip("/") in [p.rstrip("/") for p in _USER_PATH_PREFIXES]:
            raise AdapterError(src, field, "must be a directory under $HOME/ or $ADLC_HOME/ "
                               "without '..': the scan reads the operator's own directories; "
                               "a working-copy directory is a config surface")
        if isinstance(patterns, dict):
            _unknown(src, field + ".", patterns, set(BYPASS_DIR_KEYS))
            for key in BYPASS_DIR_KEYS:
                if key not in patterns:
                    raise AdapterError(src, "%s.%s" % (field, key), "is required: the map form "
                                       "is {match, depth} (REQ-662 ADR-28); the list form keeps "
                                       "the walk's own depth")
            depth = patterns["depth"]
            if isinstance(depth, bool) or not isinstance(depth, int) or \
                    not 0 <= depth <= BYPASS_DIR_MAX_DEPTH:
                raise AdapterError(src, field + ".depth", "%r is not a whole number from 0 to %d, "
                                   "the deepest the walk goes (REQ-662 ADR-28)"
                                   % (depth, BYPASS_DIR_MAX_DEPTH))
            field, patterns = field + ".match", patterns["match"]
        items = _need_list(src, field, patterns)
        if not items:
            raise AdapterError(src, field, "must not be empty: list the patterns of the files "
                               "the harness loads from it")
        for k, pattern in enumerate(items):
            pfield = "%s[%d]" % (field, k)
            _need_str(src, pfield, pattern)
            if pattern.startswith("/") or ".." in pattern.split("/") or \
                    not _DIR_PATTERN_RE.match(pattern):
                raise AdapterError(src, pfield, "%r is not a glob relative to the directory "
                                   "(letters, digits, `_.-/`, `*?[]!`, no leading `/` and no "
                                   "`..` segment)" % pattern)


def _exec_bypass_files(src, block):
    """``bypass_config_files`` (REQ-662 ADR-32): optional, a non-empty list of user files
    (``$HOME/`` or ``$ADLC_HOME/``, no ``..``, never the bare prefix and no trailing ``/``),
    each listed once, whose presence alone refuses a launch, a relaunch and a close-out at the
    bypass scan (``exec_surfaces.bypass_scan``), naming the file: one the harness rewrites, or
    reads in a way no key names, which the operator moves aside for an exec run. A link there
    counts as present, a dangling one included. A working-copy file is a config surface
    instead. A trailing ``/`` is refused because a regular file under that spelling reads as
    absent, so the entry would never refuse."""
    if "bypass_config_files" not in block:
        return
    field = "exec.bypass_config_files"
    items = _need_list(src, field, block["bypass_config_files"])
    if not items:
        raise AdapterError(src, field, "must not be empty: omit the key instead")
    roots = [p.rstrip("/") for p in _USER_PATH_PREFIXES]
    seen = []
    for i, path in enumerate(items):
        at = "%s[%d]" % (field, i)
        _need_str(src, at, path)
        if not _user_path(path) or path.rstrip("/") in roots or path.endswith("/"):
            raise AdapterError(src, at, "%r must be a file under $HOME/ or $ADLC_HOME/, without "
                               "'..' and with no trailing '/': the scan reads the operator's own "
                               "files; a working-copy file is a config surface (REQ-662 ADR-32)"
                               % (path,))
        if path in seen:
            raise AdapterError(src, at, "%r is listed twice" % path)
        seen.append(path)


#: ``exec.child_token_login``'s keys, every one required (REQ-662 ADR-21).
CHILD_TOKEN_LOGIN_KEYS = ("refused_prefixes", "refused", "accepted")


def _exec_child_token_login(src, block):
    """``child_token_login: {refused_prefixes, refused, accepted}`` (REQ-662 ADR-21), optional:
    the harness takes the child's ``GH_TOKEN`` as its own login, so the pre-flight refuses a
    scoped child token starting with one of ``refused_prefixes`` (a non-empty list of non-empty
    strings) unless the run shares the operator's credentials, naming ``refused`` (the kind of
    token) and ``accepted`` (what the harness takes instead), each a non-empty string. Absent,
    no token is checked (``sprint_exec.login_token_refusal``)."""
    if "child_token_login" not in block:
        return
    field = "exec.child_token_login"
    spec = _need_map(src, field, block["child_token_login"])
    _unknown(src, field + ".", spec, set(CHILD_TOKEN_LOGIN_KEYS))
    for key in CHILD_TOKEN_LOGIN_KEYS:
        if key not in spec:
            raise AdapterError(src, "%s.%s" % (field, key), "is required: child_token_login is "
                               "{refused_prefixes, refused, accepted} (REQ-662 ADR-21)")
    prefixes = _need_list(src, field + ".refused_prefixes", spec["refused_prefixes"])
    if not prefixes:
        raise AdapterError(src, field + ".refused_prefixes", "must not be empty: name the "
                           "prefixes of the tokens the harness rejects as its login")
    for i, prefix in enumerate(prefixes):
        _need_str(src, "%s.refused_prefixes[%d]" % (field, i), prefix)
    for key in ("refused", "accepted"):
        _need_str(src, "%s.%s" % (field, key), spec[key])


def _exec_denial_continues(src, block):
    """``denial_continues`` (REQ-662 ADR-16): ``true`` or ``false``. ``true`` says the harness
    carries on after a denial, so a run is ``denied`` only by the denials a collector reads;
    it is refused unless the block has one: ``output.format`` ``jsonl-stream`` with an
    ``output.denials`` carrying ``match``, which reads them from the stream, or a
    ``denial_transcript``, which reads them from the session transcript after exit (ADR-24).
    Without either no denial would be read, and a run the harness refused mid-session would end
    ``ok``. The converse holds for the transcript: a ``denial_transcript`` on a block that does
    not declare ``true`` is refused, naming both keys, because there a session's claim outranks
    a denial, so the denials the collector records would be read and then ignored."""
    value = DENIAL_CONTINUES_DEFAULT
    if "denial_continues" in block:
        value = _enum(src, "exec.denial_continues", block["denial_continues"], BOOLEANS)
    if value != "true":
        if "denial_transcript" in block:
            raise AdapterError(src, "exec.denial_transcript", "needs denial_continues: true, and "
                               "this block %s: without it a session's claim outranks a denial, "
                               "so the denials a denial_transcript collects would be recorded "
                               "and ignored (REQ-662 ADR-16, ADR-24)"
                               % ("declares denial_continues: false"
                                  if "denial_continues" in block
                                  else "does not declare denial_continues"))
        return
    if "denial_transcript" in block:
        return
    out = block.get("output") if isinstance(block.get("output"), dict) else {}
    denials = out.get("denials")
    if out.get("format") != "jsonl-stream" or not isinstance(denials, dict) or \
            "match" not in denials:
        raise AdapterError(src, "exec.denial_continues", "true needs output.format: "
                           "jsonl-stream and an output.denials collector with match, or a "
                           "denial_transcript: a harness that carries on after a denial is read "
                           "as denied only from the denials a collector reads, and this block "
                           "declares neither (REQ-662 ADR-16, ADR-24)")


#: ``exec.denial_transcript``'s keys, every one required (REQ-662 ADR-24): where the session
#: transcript lives (``root``, ``dir``, ``name``) and which records mean what.
DENIAL_TRANSCRIPT_KEYS = ("root", "dir", "name", "prompt", "end", "denial", "command")
#: The record keys' own keys, every one required: the launch's prompt record, the session's
#: last record, a denial record, and the tool call a denial refused.
DENIAL_TRANSCRIPT_RECORDS = {
    "prompt": ("key", "equals", "text"),
    "end": ("key", "equals", "absent"),
    "denial": ("key", "equals", "text", "match"),
    "command": ("calls", "name_key", "name", "arg"),
}
#: The record keys whose value is a key path into a record; ``equals`` and ``name`` are values
#: and ``match`` a list of substrings.
_DENIAL_TRANSCRIPT_PATHS = ("key", "text", "absent", "calls", "name_key", "arg")
_TRANSCRIPT_DIR_RE = re.compile(r"^[A-Za-z0-9_.{}/-]+\Z")
_TRANSCRIPT_NAME_RE = re.compile(r"^[A-Za-z0-9_.*-]+\Z")


def _exec_denial_transcript(src, block):
    """``denial_transcript: {root, dir, name, prompt, end, denial, command}`` (REQ-662 ADR-24),
    optional: the harness records a denial only in its session transcript, which the engine
    reads after exit. ``root`` is a path under ``$HOME/``; ``dir`` a relative path holding
    ``{session_id}`` once, no other placeholder and no empty, ``.`` or ``..`` segment; ``name``
    a file name with at most one ``*``. ``prompt``, ``end``, ``denial`` and ``command`` say
    which records mean what, each key required, a key path never with an empty segment, and
    ``denial.match`` a non-empty list of non-empty substrings. It needs ``denial_continues:
    true`` (:func:`_exec_denial_continues`, read after this one, so a malformed transcript is
    refused as itself first)."""
    if "denial_transcript" not in block:
        return
    field = "exec.denial_transcript"
    spec = _need_map(src, field, block["denial_transcript"])
    _unknown(src, field + ".", spec, set(DENIAL_TRANSCRIPT_KEYS))
    for key in DENIAL_TRANSCRIPT_KEYS:
        if key not in spec:
            raise AdapterError(src, "%s.%s" % (field, key), "is required: denial_transcript is "
                               "{%s} (REQ-662 ADR-24)" % ", ".join(DENIAL_TRANSCRIPT_KEYS))
    _home_path(src, field + ".root", _need_str(src, field + ".root", spec["root"]))
    directory = _need_str(src, field + ".dir", spec["dir"])
    stripped = directory.replace("{session_id}", "")
    if directory.count("{session_id}") != 1 or "{" in stripped or "}" in stripped:
        raise AdapterError(src, field + ".dir", "%r must hold {session_id} exactly once and no "
                           "other placeholder: the transcript is the launch's own session's"
                           % directory)
    if {"", ".", ".."} & set(directory.split("/")):
        raise AdapterError(src, field + ".dir", "%r has an empty, `.` or `..` segment: it is a "
                           "path below root, and never leaves it" % directory)
    if not _TRANSCRIPT_DIR_RE.match(directory):
        raise AdapterError(src, field + ".dir", "%r must be letters, digits, `.`, `_`, `-` and "
                           "`/` besides {session_id}" % directory)
    name = _need_str(src, field + ".name", spec["name"])
    if not _TRANSCRIPT_NAME_RE.match(name) or name.count("*") > 1 or name in (".", ".."):
        raise AdapterError(src, field + ".name", "%r must be a file name: no `/`, at most one "
                           "`*`, and otherwise letters, digits, `.`, `_` and `-`" % name)
    for record, keys in DENIAL_TRANSCRIPT_RECORDS.items():
        rfield = "%s.%s" % (field, record)
        sub = _need_map(src, rfield, spec[record])
        _unknown(src, rfield + ".", sub, set(keys))
        for key in keys:
            kfield = "%s.%s" % (rfield, key)
            if key not in sub:
                raise AdapterError(src, kfield, "is required: %s is {%s} (REQ-662 ADR-24)"
                                   % (record, ", ".join(keys)))
            if key == "match":
                items = _need_list(src, kfield, sub[key])
                if not items:
                    raise AdapterError(src, kfield, "must not be empty: a record is a denial "
                                       "when its text holds one of these substrings (REQ-662 "
                                       "ADR-24)")
                for k, item in enumerate(items):
                    _need_str(src, "%s[%d]" % (kfield, k), item)
                continue
            value = _need_str(src, kfield, sub[key])
            if key in _DENIAL_TRANSCRIPT_PATHS and not _KEY_PATH_RE.match(value):
                raise AdapterError(src, kfield, "%r is not a dotted key path (`key` or `a.b`, "
                                   "no empty segment)" % value)


#: ``exec.usage_transcript``'s keys, every one required (REQ-742 ADR-6): where the session
#: transcript lives (``root``, ``dir``, ``name``), which records carry usage (``record``),
#: and where in such a record the message id, its time and its usage counts are.
USAGE_TRANSCRIPT_KEYS = ("root", "dir", "name", "record", "id", "timestamp", "usage", "fields")
_USAGE_FIELD_RE = re.compile(r"^[a-z0-9_]{1,64}\Z")
_USAGE_DIR_RE = re.compile(r"^[A-Za-z0-9_.*-]*\Z")
_USAGE_NAME_RE = re.compile(r"^[A-Za-z0-9_.{}-]+\Z")


def _exec_usage_transcript(src, block):
    """``usage_transcript: {root, dir, name, record, id, timestamp, usage, fields}`` (REQ-742
    ADR-6), optional: the session transcript the engine reads the session's own token usage
    from, after the harness exits. ``root`` is a path under ``$HOME/``; ``dir`` one directory
    level below it (``*`` at most once, letters, digits, ``.``, ``_``, ``-``), or empty for
    none; ``name`` a file name holding ``{session_id}`` exactly once and no other
    placeholder, so the transcript is the launch's own session's. ``record`` is ``{key,
    equals}``, the records that carry usage; ``id``, ``timestamp`` and ``usage`` are key paths
    into such a record; ``fields`` the non-empty list of usage counts summed into tokens."""
    if "usage_transcript" not in block:
        return
    field = "exec.usage_transcript"
    spec = _need_map(src, field, block["usage_transcript"])
    _unknown(src, field + ".", spec, set(USAGE_TRANSCRIPT_KEYS))
    for key in USAGE_TRANSCRIPT_KEYS:
        if key not in spec:
            raise AdapterError(src, "%s.%s" % (field, key), "is required: usage_transcript is "
                               "{%s} (REQ-742 ADR-6)" % ", ".join(USAGE_TRANSCRIPT_KEYS))
    _home_path(src, field + ".root", _need_str(src, field + ".root", spec["root"]))
    directory = _need_str(src, field + ".dir", spec["dir"])
    if not _USAGE_DIR_RE.match(directory) or directory.count("*") > 1 or directory in (".", ".."):
        raise AdapterError(src, field + ".dir", "%r must be one directory name below root: no "
                           "`/`, at most one `*`, and otherwise letters, digits, `.`, `_` and `-`"
                           % directory)
    name = _need_str(src, field + ".name", spec["name"])
    stripped = name.replace("{session_id}", "")
    if (not _USAGE_NAME_RE.match(name) or name.count("{session_id}") != 1 or "{" in stripped
            or "}" in stripped):
        raise AdapterError(src, field + ".name", "%r must be a file name holding {session_id} "
                           "exactly once and no other placeholder: the transcript is the "
                           "launch's own session's" % name)
    rfield = field + ".record"
    record = _need_map(src, rfield, spec["record"])
    _unknown(src, rfield + ".", record, {"key", "equals"})
    for key in ("key", "equals"):
        if key not in record:
            raise AdapterError(src, "%s.%s" % (rfield, key), "is required: record is {key, equals}")
    if not _KEY_PATH_RE.match(_need_str(src, rfield + ".key", record["key"])):
        raise AdapterError(src, rfield + ".key", "%r is not a dotted key path" % record["key"])
    _need_str(src, rfield + ".equals", record["equals"])
    for key in ("id", "timestamp", "usage"):
        value = _need_str(src, "%s.%s" % (field, key), spec[key])
        if not _KEY_PATH_RE.match(value):
            raise AdapterError(src, "%s.%s" % (field, key), "%r is not a dotted key path (`key` "
                               "or `a.b`, no empty segment)" % value)
    items = _need_list(src, field + ".fields", spec["fields"])
    if not items:
        raise AdapterError(src, field + ".fields", "must not be empty: a record's tokens are "
                           "the sum of these usage counts (REQ-742 ADR-6)")
    for k, item in enumerate(items):
        if not _USAGE_FIELD_RE.match(_need_str(src, "%s.fields[%d]" % (field, k), item)):
            raise AdapterError(src, "%s.fields[%d]" % (field, k), "%r is not a usage count name "
                               "(lowercase letters, digits and `_`)" % item)


def _exec_shell_timeout(src, spec):
    """``shell_timeout_s: {value, verified, delegate}`` (REQ-662 BR-10). ``supported`` means a
    verified value of at least ``DELEGATE_MIN_TIMEOUT_S``; ``verified`` is ``true`` or
    ``false`` as written, the way this loader reads every boolean."""
    field = "exec.shell_timeout_s"
    _need_map(src, field, spec)
    _unknown(src, field + ".", spec, {"value", "verified", "delegate"})
    for key in ("value", "verified", "delegate"):
        if key not in spec:
            raise AdapterError(src, "%s.%s" % (field, key), "is required")
    value = spec["value"]
    if value != "unknown" and not (isinstance(value, int) and value > 0):
        raise AdapterError(src, field + ".value", "%r is not a whole number of seconds or "
                           "unknown" % (value,))
    verified = _enum(src, field + ".verified", spec["verified"], ("true", "false"))
    if verified == "true" and value == "unknown":
        raise AdapterError(src, field + ".verified", "true needs a measured value")
    delegate = _enum(src, field + ".delegate", spec["delegate"], TIMEOUT_DELEGATES)
    if delegate == "supported" and not (verified == "true"
                                        and value >= DELEGATE_MIN_TIMEOUT_S):
        raise AdapterError(src, field + ".delegate", "supported needs a verified value of at "
                           "least %d s; declare unsupported" % DELEGATE_MIN_TIMEOUT_S)


def _exec_output(src, block):
    """``output`` (REQ-662 ADR-6). ``format`` is how stdout is parsed; ``source`` is where the
    final message is read. Under ``format: json`` a field is a key path into the result object
    (``key`` or ``a.b``); under ``jsonl-stream`` it is ``{event, key}``, a key path inside the
    event whose ``type`` is ``event``, the required ``terminal_event`` names the event a
    complete stream carries, and the optional ``failed_event`` names the one a stream the
    harness ended itself carries in its place (BUG-309). Under ``source: file``, ``final_message`` is exactly
    ``{last_message}``, the placeholder that names the file the harness writes its last
    message to, and it must be a whole token of ``launch`` (and of ``resume``), or the engine
    would read a file the harness was never told to write. Under ``jsonl-stream`` alone,
    ``denials`` may also carry ``match``, a non-empty list of substrings: a record of that event
    is a denial when its value at ``key`` holds one (REQ-662 ADR-16); beside ``match``,
    ``command`` says where the refused command is read (:func:`_denial_command`). Under
    ``json`` alone, ``status`` may name the harness's own outcome (:func:`_output_status`)."""
    out = block["output"]
    if not isinstance(out, dict):
        raise AdapterError(src, "exec.output", "must be a mapping {format, source, final_message, "
                           "session_id} at exec_schema_version %d" % EXEC_SCHEMA_VERSION)
    _unknown(src, "exec.output.", out, set(_EXEC_OUTPUT_REQUIRED) | set(_EXEC_OUTPUT_PATHS)
             | set(_EXEC_OUTPUT_STREAM_ONLY) | set(_EXEC_OUTPUT_STREAM_OPTIONAL)
             | set(_EXEC_OUTPUT_JSON_ONLY))
    for key in _EXEC_OUTPUT_REQUIRED:
        if key not in out:
            raise AdapterError(src, "exec.output." + key, "is required")
    fmt = _enum(src, "exec.output.format", out["format"], OUTPUT_FORMATS)
    source = _enum(src, "exec.output.source", out["source"], OUTPUT_SOURCES)
    if "terminal_event" in out:
        if fmt != "jsonl-stream":
            raise AdapterError(src, "exec.output.terminal_event", "is read under format: "
                               "jsonl-stream only: a json result has no events")
        event = _need_str(src, "exec.output.terminal_event", out["terminal_event"])
        if not _EVENT_TYPE_RE.match(event):
            raise AdapterError(src, "exec.output.terminal_event", "%r is not an event type"
                               % (event,))
    elif fmt == "jsonl-stream":
        raise AdapterError(src, "exec.output.terminal_event", "is required under format: "
                           "jsonl-stream: without it, a stream cut between two whole lines "
                           "parses as complete")
    if "failed_event" in out:
        if fmt != "jsonl-stream":
            raise AdapterError(src, "exec.output.failed_event", "is read under format: "
                               "jsonl-stream only: a json result has no events")
        event = _need_str(src, "exec.output.failed_event", out["failed_event"])
        if not _EVENT_TYPE_RE.match(event):
            raise AdapterError(src, "exec.output.failed_event", "%r is not an event type"
                               % (event,))
        if event == out["terminal_event"]:
            raise AdapterError(src, "exec.output.failed_event", "is the terminal_event %r: "
                               "every completed turn would read as one the harness ended"
                               % (event,))
    if "sandboxed" in out and fmt != "jsonl-stream":
        raise AdapterError(src, "exec.output.sandboxed", "is read under format: jsonl-stream "
                           "only: it names the event of the harness's own tool record, and a "
                           "json result has none (REQ-662 ADR-14)")
    if "status" in out:
        _output_status(src, fmt, out["status"])
    for key in _EXEC_OUTPUT_PATHS:
        if key not in out:
            continue
        field, value = "exec.output." + key, out[key]
        if key == "final_message" and source == "file":
            if value != _LAST_MESSAGE:
                raise AdapterError(src, field, "under source: file, must be exactly %s, the "
                                   "placeholder the engine fills with the file the harness "
                                   "writes its last message to; it is %r" % (_LAST_MESSAGE,
                                                                             value))
            for argv in ("launch", "resume"):
                if argv in block and value not in block[argv]:
                    raise AdapterError(src, field, "%s is not a whole token of exec.%s"
                                       % (value, argv))
        elif fmt == "json":
            if key in _EXEC_OUTPUT_MATCHED and isinstance(value, dict) and "match" in value:
                raise AdapterError(src, field + ".match", "is read under format: jsonl-stream "
                                   "only: a json result lists its denials, and no substring "
                                   "is matched (REQ-662 ADR-16)")
            if not isinstance(value, str) or not _KEY_PATH_RE.match(value):
                raise AdapterError(src, field, "must be a key path into the JSON result "
                                   "(`key` or `a.b`)")
        else:
            if not isinstance(value, dict):
                raise AdapterError(src, field, "must be {event, key} under format: "
                                   "jsonl-stream")
            _unknown(src, field + ".", value, {"event", "key"} | (
                {"match", "command"} if key in _EXEC_OUTPUT_MATCHED else set()))
            _need_str(src, field + ".event", value.get("event"))
            if not isinstance(value.get("key"), str) or not _KEY_PATH_RE.match(value["key"]):
                raise AdapterError(src, field + ".key", "must be a key path into the event "
                                   "(`key` or `a.b`)")
            if "match" in value:
                match = _need_list(src, field + ".match", value["match"])
                if not match:
                    raise AdapterError(src, field + ".match", "must not be empty: a record is "
                                       "a denial when its value at key holds one of these "
                                       "substrings (REQ-662 ADR-16)")
                for k, item in enumerate(match):
                    _need_str(src, "%s.match[%d]" % (field, k), item)
            if "command" in value:
                _denial_command(src, field, value)


def _output_status(src, fmt, spec):
    """``output.status: {key, ok}`` (REQ-662 ADR-23), under ``format: json`` only: ``key`` is a
    key path into the result object and ``ok`` the value it holds when the harness says the turn
    succeeded, both non-empty strings. A result whose value there is anything else, or absent,
    is a parse failure, so exit ``0`` alone is not ``ok``."""
    field = "exec.output.status"
    if fmt != "json":
        raise AdapterError(src, field, "is read under format: json only: it is a key of the one "
                           "result object, and a stream has none (REQ-662 ADR-23)")
    _need_map(src, field, spec)
    _unknown(src, field + ".", spec, set(OUTPUT_STATUS_KEYS))
    for key in OUTPUT_STATUS_KEYS:
        if key not in spec:
            raise AdapterError(src, "%s.%s" % (field, key), "is required: output.status is "
                               "{key, ok} (REQ-662 ADR-23)")
        _need_str(src, "%s.%s" % (field, key), spec[key])
    if not _KEY_PATH_RE.match(spec["key"]):
        raise AdapterError(src, field + ".key", "must be a key path into the JSON result "
                           "(`key` or `a.b`)")


def _denial_command(src, field, denials):
    """``output.denials.command: {event, key, join}`` (REQ-662 ADR-16), read beside ``match``
    only: where the command a denial refused is. The request a denial answers is the latest
    event of type ``event``, the denial itself included, whose value at ``join`` equals the
    denial's; the command is its string at ``key``. With ``event`` the denial's own event,
    ``join`` may be left out and the denial itself is read."""
    cfield = field + ".command"
    if "match" not in denials:
        raise AdapterError(src, cfield, "is read only beside match: without it the block keeps "
                           "the denial list the harness writes (REQ-662 ADR-16)")
    spec = _need_map(src, cfield, denials["command"])
    _unknown(src, cfield + ".", spec, set(DENIAL_COMMAND_KEYS))
    for key in ("event", "key"):
        if key not in spec:
            raise AdapterError(src, "%s.%s" % (cfield, key), "is required")
    event = _need_str(src, cfield + ".event", spec["event"])
    if not _EVENT_TYPE_RE.match(event):
        raise AdapterError(src, cfield + ".event", "%r is not an event type" % (event,))
    for key in ("key", "join"):
        if key in spec and (not isinstance(spec[key], str) or not _KEY_PATH_RE.match(spec[key])):
            raise AdapterError(src, "%s.%s" % (cfield, key), "must be a key path into the event "
                               "(`key` or `a.b`)")
    if "join" not in spec and event != denials["event"]:
        raise AdapterError(src, cfield + ".join", "is required when command.event (%s) is not "
                           "the denial's own event (%s): it is the key path the denial and the "
                           "request it answers share" % (event, denials["event"]))


def _exec_block(src, block, data, toolkit=None):
    """The ExecAdapter block at exec schema 2 (REQ-659 BR-3, REQ-662 ADR-1): closed keys,
    each with its shape, and the keys one render form reads only on that form. ``toolkit``
    is where ``exits`` finds ``templates/permissions.yml``.

    A block without ``exec_schema_version`` stays the opaque map REQ-657 allowed.
    """
    version = block["exec_schema_version"]
    if version != EXEC_SCHEMA_VERSION:
        raise AdapterError(src, "exec.exec_schema_version", "%r is not a version this loader "
                           "knows (%d)%s" % (version, EXEC_SCHEMA_VERSION,
                                             "; version 1 is REQ-659's shape, which REQ-662 "
                                             "widened: migrate the block" if version == 1
                                             else ""))
    _unknown(src, "exec.", block, _EXEC_KEYS)
    for key in _EXEC_REQUIRED:
        if key not in block:
            raise AdapterError(src, "exec." + key, "is required at exec_schema_version %d"
                               % EXEC_SCHEMA_VERSION)
    _exec_forms(src, block, data)
    _exec_working_copy(src, block, data)
    _exec_trust_grant(src, block, data)
    _exec_trust_watch(src, block)
    _exec_fence_runner_env(src, block, data)
    _exec_fence_runner_launcher(src, block, data)
    _need_str(src, "exec.harness_version", block["harness_version"])
    _enum(src, "exec.status", block["status"], EXEC_STATUSES)
    _exec_probes(src, block, _enum(src, "exec.verification", block["verification"],
                                   EXEC_VERIFICATIONS))
    _exec_sandbox_write(src, block, data)
    _exec_exits(src, block, data, toolkit)
    for key in ("allow_flag", "deny_flag", "add_dir_flag", "shell_rule", "shell_rule_exact",
                "trust_notice"):
        if key in block:
            _need_str(src, "exec." + key, block[key])
    for key in ("launch", "resume", "allow_tools", "forbidden_flags", "env_passthrough",
                "auth_env", "config_isolation", "config_isolation_help", "residuals",
                "operator_flags"):
        if key in block:
            for i, item in enumerate(_need_list(src, "exec." + key, block[key])):
                if key == "config_isolation" and item == "":
                    continue   # an empty value is an argument: `--setting-sources ""` (BUG-260)
                _need_str(src, "exec.%s[%d]" % (key, i), item)
    _exec_env(src, block, data)
    if "resume" in block and "{session_id}" not in block["resume"]:
        raise AdapterError(src, "exec.resume", "must hold {session_id} as a whole token: a "
                           "resume that names no session resumes nothing")
    for i, flag in enumerate(block.get("operator_flags", [])):
        if not _FLAG_NAME_RE.match(flag):
            raise AdapterError(src, "exec.operator_flags[%d]" % i, "%r is not a flag name "
                               "(`--name` or `-n`)" % flag)
    _exec_prompt(src, block)
    _enum(src, "exec.context_delivery", block["context_delivery"], CONTEXT_DELIVERIES)
    _enum(src, "exec.rules_reload", block["rules_reload"], RULES_RELOADS)
    _enum(src, "exec.matcher", block["matcher"], MATCHERS)
    if "rule_file" in block:
        _project_path(src, "exec.rule_file", block["rule_file"])
    policy = _need_str(src, "exec.user_policy_file", block["user_policy_file"])
    if policy != "none":
        if not _user_path(policy):
            raise AdapterError(src, "exec.user_policy_file", "%r must be none or a path under "
                               "$HOME/ or $ADLC_HOME/ without '..'" % policy)
        if block["deny_render"] != "file":
            raise AdapterError(src, "exec.user_policy_file", "is written only with deny_render: "
                               "file (this block declares %s); declare none"
                               % block["deny_render"])
    _exec_surfaces(src, block)
    _exec_settings_values(src, block)
    _exec_bypass_dirs(src, block)
    _exec_bypass_files(src, block)
    _exec_shell_timeout(src, block["shell_timeout_s"])
    if "close_out" in block:
        _enum(src, "exec.close_out", block["close_out"], CLOSE_OUTS)
    if "denied_stderr" in block:
        pattern = _need_str(src, "exec.denied_stderr", block["denied_stderr"])
        try:
            re.compile(pattern)
        except re.error as exc:
            raise AdapterError(src, "exec.denied_stderr", "is not a regular expression: %s"
                               % exc)
    _exec_output(src, block)
    _exec_denial_transcript(src, block)
    _exec_usage_transcript(src, block)
    _exec_denial_continues(src, block)
    _exec_child_token_login(src, block)
    _exec_session_record(src, block)
    for i, item in enumerate(block.get("allow_tools", [])):
        if item in EXEC_FILE_TOOLS:
            raise AdapterError(src, "exec.allow_tools[%d]" % i,
                               "%s is a file tool, and a bare file tool admits every path; "
                               "scope it under exec.file_rules (BUG-265)" % item)
    if "file_rules" in block:
        rules = block["file_rules"]
        if not isinstance(rules, dict):
            raise AdapterError(src, "exec.file_rules", "must be a mapping of write and read")
        _unknown(src, "exec.file_rules.", rules, {"write", "read"})
        for kind in ("write", "read"):
            for i, item in enumerate(_need_list(src, "exec.file_rules." + kind,
                                                rules.get(kind, []))):
                _need_str(src, "exec.file_rules.%s[%d]" % (kind, i), item)
                if "{root}" not in item:
                    raise AdapterError(src, "exec.file_rules.%s[%d]" % (kind, i),
                                       "must hold {root}: a file rule with no path admits "
                                       "every path (BUG-265)")
    if "fence_runner" in block:
        runner = _need_str(src, "exec.fence_runner", block["fence_runner"])
        if not _TOOLKIT_REL_RE.match(runner) or ".." in runner.split("/"):
            raise AdapterError(src, "exec.fence_runner", "must be a toolkit-relative path with no "
                               "`..` segment: the engine resolves it under ToolkitRoot (REQ-682)")
    for key in ("allow_extra", "allow_extra_exact", "engine_deny"):
        for i, item in enumerate(_need_list(src, "exec." + key, block.get(key, []))):
            _token_list(src, "exec.%s[%d]" % (key, i), item)
            first = str(item[0])
            why = first_token_problem(first) if key != "engine_deny" else None
            if why:
                raise AdapterError(src, "exec.%s[%d]" % (key, i),
                                   "first token %r %s, so the allow would admit any command "
                                   "(REQ-682 BR-7, REQ-662 BR-3)" % (first, why))
    _exec_exact_form(src, block)
    codes = _need_map(src, "exec.exit_codes", block["exit_codes"])
    for code, klass in codes.items():
        # Quoted, in canonical form: exit_class looks a code up as str(rc).
        if not isinstance(code, str) or not code.lstrip("-").isdigit() or \
                str(int(code)) != code:
            raise AdapterError(src, "exec.exit_codes", "%r is not an exit code" % (code,))
        _enum(src, "exec.exit_codes." + code, klass, EXIT_CLASSES)
    if codes.get("0") != "ok":
        raise AdapterError(src, "exec.exit_codes", "must map \"0\" to ok (REQ-659 BR-21), and "
                           "maps it to %r" % (codes.get("0"),))
    if "settings_keys" in block:
        settings = _need_map(src, "exec.settings_keys", block["settings_keys"])
        _unknown(src, "exec.settings_keys.", settings, {"allow", "deny"})
        # Empty: the harness has no settings document (REQ-662 ADR-13), so `{settings}` is not
        # a placeholder this block declares, and a template holding it is refused.
        for key in ("launch", "resume", "config_isolation") if not settings else ():
            for i, token in enumerate(block.get(key) or []):
                if "{settings}" in token:
                    raise AdapterError(src, "exec.%s[%d]" % (key, i), "holds {settings}, and "
                                       "exec.settings_keys is empty: with no settings document "
                                       "{settings} is not a placeholder this block declares "
                                       "(REQ-662 ADR-13)")
    if "sandbox_refuse" in block:
        _unknown(src, "exec.sandbox_refuse.", _need_map(src, "exec.sandbox_refuse",
                                                        block["sandbox_refuse"]), {"files", "key"})
    if not block["forbidden_flags"]:
        raise AdapterError(src, "exec.forbidden_flags", "must not be empty: it carries the "
                           "engine-wide vocabulary (REQ-659 BR-8)")
    missing = [f for f in ENGINE_FORBIDDEN_FLAGS if f not in block["forbidden_flags"]]
    if missing:
        raise AdapterError(src, "exec.forbidden_flags", "must carry the engine-wide vocabulary; "
                           "missing %s" % ", ".join(missing))


def _exec_exact_form(src, block):
    """A block on a form that spells its rules through ``shell_rule`` with no
    ``shell_rule_exact`` has no exact form (REQ-662 ADR-22, BR-4): the harness matches every rule
    as a prefix. A deny it cannot spell is refused, never silently widened, so an ``engine_deny``
    entry holding ``*`` (its spelling is the exact form's, BUG-269) is refused, and so is any
    ``allow_extra_exact`` entry, each naming the entry."""
    forms = [value for (_axis, value), _req in _EXEC_FORM_KEYS["shell_rule_exact"]]
    if block["allow_render"] not in forms or "shell_rule_exact" in block:
        return
    for i, item in enumerate(block.get("engine_deny") or []):
        if any("*" in str(tok) for tok in item):
            raise AdapterError(src, "exec.engine_deny[%d]" % i, "%r holds `*`, whose spelling is "
                               "the exact form's, and this block declares no shell_rule_exact: "
                               "the harness has no exact form, so the glob deny cannot be "
                               "spelled (REQ-662 ADR-22, BR-4)" % (item,))
    extras = block.get("allow_extra_exact") or []
    if extras:
        raise AdapterError(src, "exec.allow_extra_exact[0]", "%r is an exact allow, and this "
                           "block declares no shell_rule_exact: the harness has no exact form, "
                           "so it would be spelled as a prefix and admit more than it names "
                           "(REQ-662 ADR-22, BR-4)" % (extras[0],))


def _config_surface(src, field, spec):
    """The ``config`` surface's owned values: what a merge adds and what it refuses."""
    values = _need_map(src, field + ".values", spec.get("values"))
    owned = spec.get("owned_keys", [])
    for key, value in values.items():
        if key not in owned:
            raise AdapterError(src, field + ".values." + key, "not in owned_keys")
        _need_str(src, field + ".values." + key, value)
    if sorted(values) != sorted(owned):
        raise AdapterError(src, field + ".owned_keys", "each owned key needs a value")
    for key, refused in _need_map(src, field + ".refuse", spec.get("refuse", {})).items():
        if key not in owned:
            raise AdapterError(src, field + ".refuse." + key, "not in owned_keys")
        for k, item in enumerate(_need_list(src, field + ".refuse." + key, refused)):
            _need_str(src, "%s.refuse.%s[%d]" % (field, key, k), item)
    for k, item in enumerate(_need_list(src, field + ".refuse_keys",
                                        spec.get("refuse_keys", []))):
        _need_str(src, "%s.refuse_keys[%d]" % (field, k), item)
    if "user_owned" in spec:
        owned_map = _need_map(src, field + ".user_owned", spec["user_owned"])
        _unknown(src, field + ".user_owned.", owned_map, {"table", "key"})
        _need_str(src, field + ".user_owned.table", owned_map.get("table"))
        _need_str(src, field + ".user_owned.key", owned_map.get("key"))


def _unknown(src, prefix, mapping, allowed):
    for key in mapping:
        if key not in allowed:
            raise AdapterError(src, prefix + key if prefix else key,
                               "unknown key (the schema has %s)" % ", ".join(sorted(allowed)))


def _token_list(src, field, value):
    _need_list(src, field, value)
    if not value:
        raise AdapterError(src, field, "must not be empty")
    for k, tok in enumerate(value):
        if not isinstance(tok, str) or not tok:
            raise AdapterError(src, "%s[%d]" % (field, k), "must be a non-empty string token")
        if _TOKEN_BAD_RE.search(tok):
            raise AdapterError(src, "%s[%d]" % (field, k),
                               "token %r is shell text, not an argv token" % tok)
    return [str(t) for t in value]


def _verdict(src, field, value):
    if not isinstance(value, str):
        raise AdapterError(src, field, "must be a verdict string")
    if value.startswith("widened:") and len(value) > len("widened:"):
        return value
    if value in ("narrowed", "exact"):
        raise AdapterError(src, field, "%r is not an acceptable verdict (there is no "
                                       "`narrowed`; `exact` needs no acceptance)" % value)
    return _enum(src, field, value, FIDELITY_VERDICTS + ("widened:<spelling>",))


def _version_lookup(src, value):
    """The top-level ``version_lookup: {argv, env}`` (REQ-662 ADR-12): how every reader runs the
    binary to read its version, the exec gate, ``adlc harness detect`` and the doctor rows
    alike, so they all read the version the launch runs. ``argv`` is the non-empty token list
    after the binary; ``env``, optional, the variables set for that one call, under
    ``exec.env_set``'s name rules. Top level, not under ``exec``, because readers with no exec
    block read it too. :func:`version_lookup` gives the default."""
    field = "version_lookup"
    spec = _need_map(src, field, value)
    _unknown(src, field + ".", spec, {"argv", "env"})
    if "argv" not in spec:
        raise AdapterError(src, field + ".argv", "is required: the tokens after the binary that "
                           "print its version")
    _token_list(src, field + ".argv", spec["argv"])
    if "env" in spec:
        _env_map(src, field + ".env", spec["env"])


# --------------------------------------------------------------------------
# The loader
# --------------------------------------------------------------------------
def _project_deny(src, data):
    """``project_deny``: deny-tier spellings the adapter adds at ``project`` scope, beyond
    ``templates/permissions.yml`` (BUG-326). Each renders in the format's exact form, so a
    ``*`` in it is the harness's own glob: a format with no exact form cannot spell one and
    is refused, never silently widened (BUG-269: a glob rule ending in ``:*`` matches
    nothing)."""
    fmt = (data.get("formats") or {}).get("permissions")
    if not FORMATS.get(fmt, {}).get("renders_exact"):
        raise AdapterError(src, "project_deny", "the permissions format %r has no exact form, "
                           "so a project deny cannot be spelled (BUG-326)" % (fmt,))
    items = _need_list(src, "project_deny", data["project_deny"])
    if not items:
        raise AdapterError(src, "project_deny", "must not be empty")
    for i, item in enumerate(items):
        _token_list(src, "project_deny[%d]" % i, item)


def load_adapter(path, toolkit=None, agents_dir=None, table=None):
    """Load and validate the adapter at ``path``; :class:`AdapterError` on any defect."""
    src = path
    try:
        data = harness_yaml.load_file(path)
    except harness_yaml.YamlError as exc:
        raise AdapterError(src, "yaml", str(exc))
    _need_map(src, "(top level)", data)
    _unknown(src, "", data, _TOP_KEYS)
    if "project_deny" in data:
        _project_deny(src, data)
    for key in _REQUIRED_TOP:
        if key not in data:
            raise AdapterError(src, key, "required key is missing")

    name = _need_str(src, "name", data["name"])
    base = os.path.basename(path)
    if base != name + ".yml":
        raise AdapterError(src, "name", "%r must equal the file's basename (%s)" % (name, base))
    if not isinstance(data["schema_version"], int) or \
            data["schema_version"] not in KNOWN_SCHEMA_VERSIONS:
        raise AdapterError(src, "schema_version", "%r is not a version this loader knows (%s)"
                           % (data["schema_version"],
                              ", ".join(str(v) for v in KNOWN_SCHEMA_VERSIONS)))

    binary = _need_str(src, "binary", data["binary"])
    if "version_lookup" in data:
        _version_lookup(src, data["version_lookup"])
    if "model_family" in data:
        _model_family(src, data["model_family"])
    table = detect_table() if table is None else table
    if name in table and binary not in table[name]:
        raise AdapterError(src, "binary", "%r disagrees with `adlc harness detect`'s table "
                           "for %s (%s)" % (binary, name, ", ".join(table[name])))

    paths = _need_map(src, "paths", data["paths"])
    formats = _need_map(src, "formats", data["formats"])
    for surface in paths:
        if surface not in SURFACES:
            raise AdapterError(src, "paths." + surface, "unknown surface (the schema has %s)"
                               % ", ".join(SURFACES))
        spec = _need_map(src, "paths." + surface, paths[surface])
        _unknown(src, "paths.%s." % surface, spec, _SURFACE_KEYS)
        field = "paths.%s" % surface
        mode = _need_str(src, field + ".mode", spec.get("mode"))
        if mode.startswith("via:"):
            if mode[4:] not in table:
                raise AdapterError(src, field + ".mode", "via: names an unknown harness %r"
                                   % mode[4:])
        else:
            _enum(src, field + ".mode", mode, MODES)
        has_path = "user" in spec or "project" in spec
        if (mode.startswith("via:") or mode in ("unsupported", "printed")) and has_path:
            raise AdapterError(src, field, "a %s surface declares no path" % mode)
        if mode in ("rendered", "mounted") and not has_path:
            raise AdapterError(src, field, "a %s surface declares a user or project path" % mode)
        if "user" in spec:
            upath = _need_str(src, field + ".user", spec["user"])
            if _LITERAL_HOME_RE.search(upath) or "$" in upath and not (
                    upath.startswith("$HOME/") or upath.startswith("$ADLC_HOME/")):
                raise AdapterError(src, field + ".user", "%r is a literal home-directory path; "
                                   "spell it with $HOME or $ADLC_HOME" % upath)
            if not (upath.startswith("$HOME/") or upath.startswith("$ADLC_HOME/")):
                raise AdapterError(src, field + ".user", "%r must start with $HOME/ or "
                                   "$ADLC_HOME/" % upath)
            if "/../" in upath + "/" or upath.endswith("/.."):
                raise AdapterError(src, field + ".user", "must not contain '..'")
        if "project" in spec:
            _project_path(src, field + ".project", spec["project"])
        if "also" in spec:
            _need_schema_2(src, field + ".also", data["schema_version"])
            if mode != "rendered" or "project" not in spec:
                raise AdapterError(src, field + ".also", "only a rendered surface with a project "
                                   "path adds a further file")
            for k, item in enumerate(_need_list(src, field + ".also", spec["also"])):
                ifield = "%s.also[%d]" % (field, k)
                _need_map(src, ifield, item)
                _unknown(src, ifield + ".", item, {"project", "format"})
                _project_path(src, ifield + ".project", item.get("project"))
                ifmt = _need_str(src, ifield + ".format", item.get("format"))
                if ifmt not in FORMATS or surface not in FORMATS[ifmt]["surfaces"]:
                    raise AdapterError(src, ifield + ".format", "format %r does not render the "
                                       "%s surface" % (ifmt, surface))
        if surface == "config":
            _need_schema_3(src, field, data["schema_version"])
        else:
            for key in _CONFIG_KEYS:
                if key in spec:
                    raise AdapterError(src, "%s.%s" % (field, key), "only the config surface "
                                       "takes this key")
        wmode = spec.get("write_mode", "create")
        _enum(src, field + ".write_mode", wmode, WRITE_MODES)
        if mode in ("rendered", "printed"):
            if surface not in formats:
                raise AdapterError(src, "formats." + surface, "a %s surface names its format"
                                   % mode)
        if mode == "rendered" and surface == SKILLS_SURFACE:
            _need_schema_4(src, field + ".mode", data["schema_version"])
        if wmode == "merge":
            fmt = formats.get(surface)
            if fmt not in FORMATS or not (FORMATS[fmt]["json"] or FORMATS[fmt].get("toml")):
                raise AdapterError(src, field + ".write_mode", "merge needs a JSON or TOML format")
            if FORMATS[fmt].get("toml"):
                _need_schema_3(src, field + ".write_mode", data["schema_version"])
            owned = _need_list(src, field + ".owned_keys", spec.get("owned_keys"))
            if not owned:
                raise AdapterError(src, field + ".owned_keys", "merge needs owned keys")
            for k in owned:
                _need_str(src, field + ".owned_keys[]", k)
        elif "owned_keys" in spec:
            raise AdapterError(src, field + ".owned_keys", "only a merge surface owns keys")
        if surface == "config":
            _config_surface(src, field, spec)
        if "read_by" in spec:
            if surface != "hooks":
                raise AdapterError(src, field + ".read_by", "only the hooks surface is read as-is")
            for k, other in enumerate(_need_list(src, field + ".read_by", spec["read_by"])):
                _enum(src, "%s.read_by[%d]" % (field, k), other, tuple(table))
    for surface, fmt in formats.items():
        if surface not in SURFACES:
            raise AdapterError(src, "formats." + surface, "unknown surface")
        if fmt not in FORMATS:
            raise AdapterError(src, "formats." + surface, "format %r has no registered "
                               "renderer (registered: %s)" % (fmt, ", ".join(sorted(FORMATS))))
        if surface not in FORMATS[fmt]["surfaces"]:
            raise AdapterError(src, "formats." + surface, "format %r does not render the %s "
                               "surface" % (fmt, surface))

    tool_map = _need_map(src, "tool_map", data["tool_map"])
    for tool, mapped in tool_map.items():
        _need_str(src, "tool_map." + tool, mapped)
    agents_dir = agents_dir or os.path.join(toolkit or toolkit_dir(), "agents")
    for tool in sorted(agent_tools(agents_dir)):
        if tool not in tool_map:
            raise AdapterError(src, "tool_map." + tool, "missing: an agents/*.md tools: line "
                               "uses %s (map it, or map it to `unsupported`)" % tool)

    tier_map = _need_map(src, "tier_map", data["tier_map"])
    for alias, model in tier_map.items():
        _enum(src, "tier_map." + alias, alias, ALIASES)
        _need_str(src, "tier_map." + alias, model)

    dtr = _need_map(src, "deny_tier_render", data["deny_tier_render"])
    for scope, how in dtr.items():
        _enum(src, "deny_tier_render." + scope, scope, SCOPES)
        _enum(src, "deny_tier_render." + scope, how, DENY_RENDERS)

    accepted = data.get("accepted_fidelity", {})
    _need_map(src, "accepted_fidelity", accepted)
    for key, val in accepted.items():
        field = "accepted_fidelity." + key
        if isinstance(val, dict):
            for scope, verdict in val.items():
                _enum(src, field + "." + scope, scope, ("project", "user", "exec"))
                _verdict(src, field + "." + scope, verdict)
        else:
            _verdict(src, field, val)

    if "default_mode_map" in data:
        dmm = _need_map(src, "default_mode_map", data["default_mode_map"])
        _unknown(src, "default_mode_map.", dmm, {"key", "values"})
        _need_str(src, "default_mode_map.key", dmm.get("key"))
        for k, v in _need_map(src, "default_mode_map.values", dmm.get("values")).items():
            _need_str(src, "default_mode_map.values." + k, v)

    if "exec" in data:
        if not isinstance(data["exec"], dict):
            raise AdapterError(src, "exec", "must be a mapping or absent (its keys are "
                               "REQ-659's and REQ-662's)")
        if "exec_schema_version" in data["exec"]:
            _exec_block(src, data["exec"], data, toolkit)

    trust = _need_map(src, "trust", data["trust"])
    _unknown(src, "trust.", trust, {"mechanism", "detail"})
    _enum(src, "trust.mechanism", trust.get("mechanism"), TRUST_MECHANISMS)
    _need_str(src, "trust.detail", trust.get("detail"))

    if "sandbox_can_reach_common_gitdir" in data:
        _enum(src, "sandbox_can_reach_common_gitdir", data["sandbox_can_reach_common_gitdir"],
              ("true", "false", "unverified"))
    elif data["schema_version"] >= 3:
        raise AdapterError(src, "sandbox_can_reach_common_gitdir",
                           "required at schema_version 3 and above")

    events = _need_map(src, "hook_events", data["hook_events"])
    for ev in CANONICAL_EVENTS:
        if ev not in events:
            raise AdapterError(src, "hook_events." + ev, "every canonical event must be mapped "
                               "(to the harness's event name, or `unsupported`)")
    for ev, target in events.items():
        _enum(src, "hook_events." + ev, ev, CANONICAL_EVENTS)
        if isinstance(target, dict):
            _unknown(src, "hook_events.%s." % ev, target, {"event", "matcher"})
            _need_str(src, "hook_events.%s.event" % ev, target.get("event"))
            if "matcher" in target:
                _need_str(src, "hook_events.%s.matcher" % ev, target["matcher"])
        else:
            _need_str(src, "hook_events." + ev, target)
    _enum(src, "hook_timeout_unit", data.get("hook_timeout_unit", "s"), ("s", "ms"))
    payload = _need_map(src, "hook_payload", data["hook_payload"])
    for item in PAYLOAD_ITEMS:
        if item not in payload:
            raise AdapterError(src, "hook_payload." + item, "required (a field name, or "
                               "`unsupported`)")
    for item, fieldname in payload.items():
        _enum(src, "hook_payload." + item, item, PAYLOAD_ITEMS)
        _need_str(src, "hook_payload." + item, fieldname)

    if "hook_output" in data:
        _need_schema_2(src, "hook_output", data["schema_version"])
        for hook, how in _need_map(src, "hook_output", data["hook_output"]).items():
            _enum(src, "hook_output." + hook, hook, HOOK_IDS)
            if not isinstance(how, str) or not _HOOK_OUTPUT_RE.match(how):
                raise AdapterError(src, "hook_output." + hook, "%r is not json:<key>" % (how,))

    if "hook_cwd" in data:
        _need_schema_4(src, "hook_cwd", data["schema_version"])
        if not isinstance(data["hook_cwd"], str) or not _HOOK_CWD_RE.match(data["hook_cwd"]):
            raise AdapterError(src, "hook_cwd", "%r is not a path of .. segments"
                               % (data["hook_cwd"],))
    if "hook_output_envelope" in data:
        _need_schema_4(src, "hook_output_envelope", data["schema_version"])
        _hook_output_envelope(src, data)

    if "fidelity_notes" in data:
        _need_schema_2(src, "fidelity_notes", data["schema_version"])
        for k, note in enumerate(_need_list(src, "fidelity_notes", data["fidelity_notes"])):
            _need_str(src, "fidelity_notes[%d]" % k, note)

    for k, row in enumerate(_need_list(src, "doctor_rows", data.get("doctor_rows", []))):
        field = "doctor_rows[%d]" % k
        _need_map(src, field, row)
        _unknown(src, field + ".", row, {"id", "kind", "target", "remediation", "fact",
                                         "requires"})
        _need_str(src, field + ".id", row.get("id"))
        _enum(src, field + ".kind", row.get("kind"), DOCTOR_ROW_KINDS)
        _need_str(src, field + ".remediation", row.get("remediation"))
        if "fact" in row:
            _need_schema_2(src, field + ".fact", data["schema_version"])
            _need_str(src, field + ".fact", row["fact"])
            if row.get("kind") != "path-exists":
                raise AdapterError(src, field + ".fact", "only a path-exists row states a fact")
        if "requires" in row:
            _need_schema_3(src, field + ".requires", data["schema_version"])
            _enum(src, field + ".requires", row["requires"], ROW_REQUIRES)
        target = row.get("target")
        if row.get("kind") == "marker-present":
            tmap = _need_map(src, field + ".target", target)
            _unknown(src, field + ".target.", tmap, {"path", "marker", "legacy_marker"})
            tpath = _need_str(src, field + ".target.path", tmap.get("path"))
            _need_str(src, field + ".target.marker", tmap.get("marker"))
            if "legacy_marker" in tmap:
                _need_schema_3(src, field + ".target.legacy_marker", data["schema_version"])
                _need_str(src, field + ".target.legacy_marker", tmap["legacy_marker"])
        elif row.get("kind") == "equals-render":
            tpath = _enum(src, field + ".target", target, SURFACES)
        else:
            tpath = _need_str(src, field + ".target", target)
        if ".." in tpath.split("/") or tpath.startswith(("/", "~")):
            raise AdapterError(src, field + ".target", "must be repo-relative or start with "
                               "$HOME/ or $ADLC_HOME/, without '..'")

    caps = _need_map(src, "capabilities", data["capabilities"])
    _unknown(src, "capabilities.", caps, _CAP_KEYS)
    for key in _CAP_REQUIRED:
        if key not in caps:
            raise AdapterError(src, "capabilities." + key, "required key is missing")
    for key in ("deny", "subagent_start_hook", "compact_rehook", "committable_allowlist"):
        _enum(src, "capabilities." + key, caps[key], YES_NO)
    _enum(src, "capabilities.agent_tool_restriction", caps["agent_tool_restriction"],
          RESTRICTIONS)
    if caps["agent_tool_restriction"] == "readonly-only":
        _need_str(src, "capabilities.readonly_marker", caps.get("readonly_marker"))
    _enum(src, "capabilities.allowlist_granularity", caps["allowlist_granularity"],
          GRANULARITIES)
    for k, spelling in enumerate(_need_list(src, "capabilities.git_c_spelling",
                                            caps.get("git_c_spelling", []))):
        _token_list(src, "capabilities.git_c_spelling[%d]" % k, spelling)
    for k, item in enumerate(_need_list(src, "capabilities.never_restore",
                                        caps.get("never_restore", []))):
        if isinstance(item, list):
            _token_list(src, "capabilities.never_restore[%d]" % k, item)
        else:
            _enum(src, "capabilities.never_restore[%d]" % k, item, SHAPES)
    dua = _need_map(src, "capabilities.deny_under_allow", caps.get("deny_under_allow", {}))
    for shape, rec in dua.items():
        field = "capabilities.deny_under_allow." + shape
        _enum(src, field, shape, SHAPES)
        _need_map(src, field, rec)
        _unknown(src, field + ".", rec, set(_DUA_KEYS) | {"by_hand"})
        for key in _DUA_KEYS:
            if key not in rec:
                raise AdapterError(src, field + "." + key, "required field of a deny_under_allow "
                                   "record is missing")
        _enum(src, field + ".mechanism", rec["mechanism"], ("confirm", "deny"))
        _enum(src, field + ".result", rec["result"], DUA_RESULTS)
        _need_str(src, field + ".harness_version", rec["harness_version"])
        _enum(src, field + ".source", rec["source"], ("probe", "grandfathered"))
        if "by_hand" in rec:
            _need_schema_3(src, field + ".by_hand", data["schema_version"])
            _enum(src, field + ".by_hand", rec["by_hand"], BY_HAND)
        if rec["source"] == "grandfathered" and (name, shape) != GRANDFATHERED:
            raise AdapterError(src, field + ".source", "`grandfathered` exists only for "
                               "%s's %s shape (Rule A); anything else is a probe result"
                               % GRANDFATHERED)
    if "unmatched_shapes" in caps:
        _need_schema_3(src, "capabilities.unmatched_shapes", data["schema_version"])
        for k, item in enumerate(_need_list(src, "capabilities.unmatched_shapes",
                                            caps["unmatched_shapes"])):
            _enum(src, "capabilities.unmatched_shapes[%d]" % k, item, SHAPES)
    if "unmatched_default" in caps:
        _need_schema_3(src, "capabilities.unmatched_default", data["schema_version"])
        _enum(src, "capabilities.unmatched_default", caps["unmatched_default"],
              UNMATCHED_DEFAULTS)
    if "fence_unmatchable" in caps:
        _need_schema_4(src, "capabilities.fence_unmatchable", data["schema_version"])
        _enum(src, "capabilities.fence_unmatchable", caps["fence_unmatchable"], YES_NO)
    if "printed_read_roots" in caps:
        # REQ-732 ADR-9: one read allow per root on the printed line. The root is resolved
        # when the line is printed, which only a printed permissions surface is, so a
        # committed render never carries the path (LESSON-769).
        field = "capabilities.printed_read_roots"
        _need_schema_2(src, field, data["schema_version"])
        if (data["paths"].get("permissions") or {}).get("mode") != "printed":
            raise AdapterError(src, field, "needs paths.permissions.mode: printed; a read root "
                               "is resolved only when the line is printed")
        if (data.get("formats") or {}).get("permissions") not in READ_ROOT_FORMATS:
            raise AdapterError(src, field, "formats.permissions %r prints no read allow; only "
                               "%s does, so the root would grant nothing"
                               % ((data.get("formats") or {}).get("permissions"),
                                  ", ".join(READ_ROOT_FORMATS)))
        roots = _need_list(src, field, caps["printed_read_roots"])
        for k, root in enumerate(roots):
            _enum(src, "%s[%d]" % (field, k), root, PRINTED_READ_ROOTS)
            if root in roots[:k]:
                raise AdapterError(src, "%s[%d]" % (field, k), "%r is given twice" % root)
        if "printed_read_grant" not in caps:
            raise AdapterError(src, "capabilities.printed_read_grant", "required with "
                               "printed_read_roots: it says how the roots are granted (%s), "
                               "and the committed read-root rows decide which (REQ-736 ADR-8)"
                               % ", ".join(PRINTED_READ_GRANTS))
    if "printed_read_grant" in caps:
        # REQ-736 ADR-8: the mechanism of the printed read grant. Like the roots it is
        # resolved only when the line is printed, and only a format that prints a grant
        # may carry it; with no root to grant it would load and grant nothing (LESSON-757).
        field = "capabilities.printed_read_grant"
        _need_schema_2(src, field, data["schema_version"])
        fmt = (data.get("formats") or {}).get("permissions")
        if fmt not in READ_ROOT_FORMATS:
            raise AdapterError(src, field, "formats.permissions %r prints no read grant; only "
                               "%s does" % (fmt, ", ".join(READ_ROOT_FORMATS)))
        if "printed_read_roots" not in caps:
            raise AdapterError(src, field, "names how capabilities.printed_read_roots are "
                               "granted, and there are none: it would grant nothing")
        _enum(src, field, caps["printed_read_grant"], PRINTED_READ_GRANTS)
    if "fence_broad_spelling" in caps:
        fbs = _token_list(src, "capabilities.fence_broad_spelling", caps["fence_broad_spelling"])
        if len(fbs) == 1 and fbs[0] in FIRST_TOKEN_WILDCARDS:
            raise AdapterError(src, "capabilities.fence_broad_spelling", "a bare %r is a "
                               "first-token wildcard over every shell line (BR-8)" % fbs[0])
    elif caps["allowlist_granularity"] != "command-base" and \
            caps.get("fence_unmatchable") != "yes" and \
            not (data.get("exec") or {}).get("fence_runner"):
        # Its one reader is the exec render; an adapter whose exec block names a fence runner
        # renders no fence rule there (REQ-682 ADR-8), so it has nothing to spell.
        raise AdapterError(src, "capabilities.fence_broad_spelling", "required unless the "
                           "granularity is command-base, no rule can match the fence, or the "
                           "exec block names a fence_runner")
    data["_path"] = os.path.abspath(path)
    return data


# --------------------------------------------------------------------------
# Canonical sources
# --------------------------------------------------------------------------
def load_permissions(path):
    """``templates/permissions.yml``: two tiers of argv-prefix entries (BR-6)."""
    src = path
    try:
        data = harness_yaml.load_file(path)
    except harness_yaml.YamlError as exc:
        raise AdapterError(src, "yaml", str(exc))
    _need_map(src, "(top level)", data)
    _unknown(src, "", data, {"default_mode", "comment", "entries"})
    _need_str(src, "default_mode", data.get("default_mode"))
    _need_str(src, "comment", data.get("comment"))
    seen = set()
    entries = []
    for k, entry in enumerate(_need_list(src, "entries", data.get("entries"))):
        field = "entries[%d]" % k
        _need_map(src, field, entry)
        _unknown(src, field + ".", entry, {"id", "tier", "commands", "match", "note"})
        eid = _need_str(src, field + ".id", entry.get("id"))
        if not _ID_RE.match(eid):
            raise AdapterError(src, field + ".id", "%r is not a dotted semantic id" % eid)
        if eid in seen:
            raise AdapterError(src, field + ".id", "%r is given twice" % eid)
        seen.add(eid)
        _enum(src, field + ".tier", entry.get("tier"), ("routine", "deny"))
        match = entry.get("match", "prefix")
        _enum(src, field + ".match", match, ("prefix", "exact"))
        _need_str(src, field + ".note", entry.get("note"))
        cmds = [_token_list(src, "%s.commands[%d]" % (field, j), c)
                for j, c in enumerate(_need_list(src, field + ".commands", entry.get("commands")))]
        if not cmds:
            raise AdapterError(src, field + ".commands", "must not be empty")
        entries.append({"id": eid, "tier": entry["tier"], "match": match,
                        "note": entry["note"], "commands": cmds})
    with open(path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    return {"default_mode": data["default_mode"], "comment": data["comment"],
            "entries": entries, "sha256": digest}


def load_hooks(path):
    """``templates/hooks.yml``: the canonical hook set (BR-10)."""
    src = path
    try:
        data = harness_yaml.load_file(path)
    except harness_yaml.YamlError as exc:
        raise AdapterError(src, "yaml", str(exc))
    _need_map(src, "(top level)", data)
    _unknown(src, "", data, {"hooks"})
    out = []
    seen = set()
    for k, hook in enumerate(_need_list(src, "hooks", data.get("hooks"))):
        field = "hooks[%d]" % k
        _need_map(src, field, hook)
        _unknown(src, field + ".", hook, {"id", "events", "command", "timeout_s"})
        hid = _enum(src, field + ".id", hook.get("id"), ("ethos-inject", "session-record"))
        if hid in seen:
            raise AdapterError(src, field + ".id", "%r is given twice" % hid)
        seen.add(hid)
        events = _need_list(src, field + ".events", hook.get("events"))
        for ev in events:
            _enum(src, field + ".events[]", ev, CANONICAL_EVENTS)
        _need_str(src, field + ".command", hook.get("command"))
        timeout = hook.get("timeout_s")
        if not isinstance(timeout, int) or timeout <= 0:
            raise AdapterError(src, field + ".timeout_s", "must be a positive integer (seconds)")
        out.append({"id": hid, "events": list(events), "command": hook["command"],
                    "timeout_s": timeout})
    return out


def permissions_path(toolkit=None):
    return os.path.join(toolkit or toolkit_dir(), "templates", "permissions.yml")


def hooks_path(toolkit=None):
    return os.path.join(toolkit or toolkit_dir(), "templates", "hooks.yml")
