#!/usr/bin/env python3
"""exec_adapter — the engine's view of a harness's ``exec`` block (REQ-659).

Everything harness-specific about a headless launch is data in ``harness/<name>.yml``;
this module turns that data into an argv, a child environment, an exit class and a
parsed result. No code here names a harness (conventions.md "Harness adapters are
data"). Standard library only.
"""

import json
import os
import re
import secrets
import shutil
import stat
import tempfile
from collections import namedtuple

import exec_matcher as em
import exec_prompt as ep
import harness_adapter as ha
import harness_render as hr

#: The requirement that gives the non-Claude harnesses their exec blocks, one harness per
#: stage (REQ-662 Amendments, 2026-11-17). A refusal of a harness with no block names it.
EXEC_ADAPTERS_REQ = "REQ-662"
#: Refused at launch whatever an adapter says (BR-8).
ENGINE_FORBIDDEN_FLAGS = ha.ENGINE_FORBIDDEN_FLAGS

_SESSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}\Z")
_CLAIM_RE = re.compile(r"^Terminal state: ([a-z_-]+)\s*$")
_EXTRA_RE = re.compile(r"^[A-Za-z0-9_./=+:@%,*-]+$")
#: The fence runner's resolved path, its launcher and the temp directory a launcher goes under
#: are each checked with ``harness_render.is_plain_path``: one a prefix rule matches unquoted
#: (probe row 6), so no space, quote or glob, and never a relative one (REQ-682 ADR-8).
#: A file root becomes a gitignore-style pattern, so it may hold no glob, quote, space or
#: empty, `.` or `..` segment: any of those would widen the rule (BUG-265).
_ROOT_RE = re.compile(r"^(/[A-Za-z0-9_.-]+)+$")
#: The fence runner's launcher (``exec.fence_runner_launcher: temp``, copilot-exec-manual.md
#: fact 3): a file named as the runner is, so every reader of a runner call
#: (``sprint_exec.RUNNER_CALL``, the census's runner lines) reads one made through it alike, in
#: a private directory of :data:`LAUNCHER_DIR_RE`'s shape directly under the temp directory.
LAUNCHER_NAME = "fence-run"
LAUNCHER_DIR_PREFIX = "adlc-fence-"
LAUNCHER_DIR_RE = re.compile(r"^adlc-fence-[0-9a-f]{32}\Z")
#: The temp directory of a harness whose child has no ``TMPDIR``: Node's ``os.tmpdir()``
#: default, which Copilot CLI runs on.
DEFAULT_TEMP = "/tmp"
#: The placeholders a ``launch``, ``resume`` or ``config_isolation`` template may hold. Each is
#: substituted as one whole token, never inside a longer one and never by a shell (REQ-662 BR-2).
PLACEHOLDERS = ("worktree", "last_message", "session_id", "settings", "branch")
#: Placeholders whose value is a path, and so must be absolute: a relative one would resolve
#: against whatever directory the harness runs in.
_PATH_VALUES = ("worktree", "last_message", "settings", "add_dir")
#: Anything spelled like a placeholder, so one inside a longer token is found and refused.
_BRACED_RE = re.compile(r"\{[A-Za-z0-9_]+\}")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
#: What a launch may add after its template, in this order and nothing else (REQ-662 ADR-7):
#: the operator's --harness-flag tokens, the isolation tokens, the --add-dir pair and the
#: renderer's allow and deny pairs.
ADDITIONS = ("operator", "isolation", "add_dir", "allow", "deny")
#: The render forms whose tiers the engine spells itself, rule by rule through ``shell_rule``
#: (REQ-662 ADR-22): ``flags`` puts them on the argv after ``allow_flag`` and ``deny_flag``,
#: and ``settings`` writes them to the engine's settings document only, which the argv names
#: through ``config_isolation``. Under ``file`` they travel in :meth:`ExecAdapter.rule_files`.
TIER_RENDERS = ("flags", "settings")
#: The most of a harness's own ``output.status`` value a parse failure quotes (REQ-662 ADR-23).
STATUS_TEXT_MAX = 80


#: Programs whose first argument names a subcommand: their command base is two tokens.
_SUBCOMMAND_PROGRAMS = ("git", "gh", "az", "adlc", "terraform", "gcloud", "npm", "docker",
                        "kubectl")


#: The local destructive moves REQ-662 BR-4 names. A ``deny_unsupported`` entry holding one
#: refuses the run whatever protects the branch: a forge's protection does not reach a local
#: working copy. A one-letter flag is matched inside a cluster too (``-fd`` holds ``-f``).
LOCAL_DESTRUCTIVE = (("reset", "--hard"), ("clean", "-f"), ("branch", "-D"), ("rm",),
                     ("release",))

#: One deny-tier or ``engine_deny`` command the run has no deny for (REQ-662 BR-4): its entry
#: id, its command text, why, and whether it is a local destructive move.
DenyUnsupported = namedtuple("DenyUnsupported", "entry command reason destructive")


def _nested(a, b):
    """Whether the real paths ``a`` and ``b`` are one path or one holds the other, compared
    case-folded: a case-sensitive filesystem only refuses more."""
    a, b = a.casefold().rstrip("/") + "/", b.casefold().rstrip("/") + "/"
    return a.startswith(b) or b.startswith(a)


def _temp_owner_problem(real):
    """Why the temp directory ``real`` is not one a launcher may go under, or None: it must be
    a directory owned by this user or by root, and one others can write to (group or world
    write) must be sticky, so no other user can rename or remove the launcher folder in it."""
    try:
        st = os.stat(real)
    except OSError as exc:
        return "cannot be read (%s)" % exc.__class__.__name__
    if not stat.S_ISDIR(st.st_mode):
        return "is not a directory"
    if st.st_uid not in (os.getuid(), 0):
        return "is owned by uid %d, neither this user nor root" % st.st_uid
    if st.st_mode & (stat.S_IWGRP | stat.S_IWOTH) and not st.st_mode & stat.S_ISVTX:
        return "is writable by others (mode %04o) and not sticky" % stat.S_IMODE(st.st_mode)
    return None


def _real_path(path):
    """The real path of the absolute ``path``, or None when it cannot be read with certainty.

    A path not there yet (a working copy the engine has not made) reads as the real path of
    its nearest existing ancestor with the rest appended, so a link above it is still
    resolved. Each leading component is looked at first: one that exists but cannot be looked
    at (``PermissionError``, a loop) could hide a link to anywhere, so it is None, and the
    caller refuses rather than compare a spelling that may not be where it leads."""
    path = str(path)
    if not path.startswith("/") or "\x00" in path:
        return None
    parts = path.split("/")
    try:
        for end in range(2, len(parts) + 1):
            try:
                os.lstat("/".join(parts[:end]) or "/")
            except (FileNotFoundError, NotADirectoryError):
                break
        return os.path.realpath(path)
    except (OSError, ValueError):
        return None


def temp_dir(child_env, avoid=()):
    """The system temp directory a harness started with ``child_env`` reads, by its real path:
    ``TMPDIR`` where it is an absolute path naming a directory, as Node's ``os.tmpdir()`` reads
    it, else :data:`DEFAULT_TEMP`. Copilot CLI 1.0.119 let a headless command touch that
    directory under its given and its real spelling, and ``/tmp`` beside it, and refused a path
    outside it and the working directory (copilot-exec-manual.md fact 3). A directory whose
    real path a prefix rule cannot match unquoted refuses: no allow could name a launcher
    there.

    Because a session may write anywhere under it, the directory is refused when it is owned by
    neither this user nor root, when others can write to it and it is not sticky, and when it,
    or the real path of :data:`DEFAULT_TEMP` that the harness admits beside it, is, holds or
    sits inside the child's ``HOME``, this process's ``HOME``, the toolkit root this module
    runs from, or any path in ``avoid``: a write there would reach the harness's own
    configuration, the runner or a repository. ``avoid`` holds paths or ``(name, path)``
    pairs, the name said in the refusal (the engine's primary repository, each repository and
    working copy, the close-out's working copy and its ToolkitRoot,
    ``sprint_exec.launcher_avoid``); one that is not absolute, or whose real path cannot be
    read (:func:`_real_path`), refuses. Each is compared by its real path, one not there yet
    by its nearest existing ancestor's."""
    tmp = child_env.get("TMPDIR") or ""
    base = tmp if tmp.startswith("/") and "\x00" not in tmp and os.path.isdir(tmp) \
        else DEFAULT_TEMP
    real = os.path.realpath(base)
    if real == "/" or not hr.is_plain_path(real):
        raise ExecRefused("the temp directory %r is not a plain absolute path a prefix rule can "
                          "match, so no allow can name a fence-runner launcher under it: nothing "
                          "is launched" % real)
    why = _temp_owner_problem(real)
    if why:
        raise ExecRefused("the temp directory %s %s, so a fence-runner launcher there could be "
                          "replaced by another user: nothing is launched" % (real, why))
    import toolkit_root
    try:
        toolkit = toolkit_root.toolkit_root()
    except toolkit_root.ToolkitRootError as exc:
        raise ExecRefused(str(exc))
    guarded = [("HOME", child_env.get("HOME")), ("HOME", os.environ.get("HOME")),
               ("the toolkit root", toolkit)]
    for item in avoid:
        name, path = item if isinstance(item, tuple) else ("the path", item)
        if not path:
            continue
        if not str(path).startswith("/"):
            raise ExecRefused("%s %r is not an absolute path, so whether the temp directory %s "
                              "reaches it is unknown: nothing is launched"
                              % (name, str(path), real))
        guarded.append((name, path))
    # The harness admits `/tmp` beside TMPDIR (fact 3): a session may write under either.
    roots = [(real, "set TMPDIR to a directory outside it")]
    admitted = os.path.realpath(DEFAULT_TEMP)
    if admitted != real:
        roots.append((admitted, "move it out of %s, which the harness lets a session write "
                                "whatever TMPDIR names" % admitted))
    for name, path in guarded:
        if not path or not str(path).startswith("/"):
            continue
        other = _real_path(path)
        if other is None:
            raise ExecRefused("%s %r cannot be read with certainty, so whether the temp "
                              "directory %s reaches it is unknown: nothing is launched"
                              % (name, str(path), real))
        for root, remedy in roots:
            if _nested(root, other):
                raise ExecRefused("the temp directory %s is, holds or sits inside %s %s, where "
                                  "a session that may write anywhere under it would reach it: "
                                  "%s, then run again" % (root, name, other, remedy))
    return real


def is_launcher(path):
    """Whether ``path`` is a launcher path :func:`new_launcher` makes: plain
    (``harness_render.is_plain_path``), named :data:`LAUNCHER_NAME`, in a directory of
    :data:`LAUNCHER_DIR_RE`'s shape. ``fence_run.called_as`` reads the launcher it was called
    through with this check."""
    path = str(path or "")
    return (hr.is_plain_path(path) and os.path.basename(path) == LAUNCHER_NAME
            and bool(LAUNCHER_DIR_RE.match(os.path.basename(os.path.dirname(path)))))


def check_launcher(path):
    """``path`` when it :func:`is_launcher`. Anything else is :class:`ExecRefused`: the allow
    and every runner line name this path."""
    if not is_launcher(path):
        raise ExecRefused("fence-runner launcher %r is not <temp>/%s<32 hex>/%s at a path a "
                          "prefix rule can match: nothing is launched"
                          % (str(path or ""), LAUNCHER_DIR_PREFIX, LAUNCHER_NAME))
    return str(path)


def new_launcher(child_env, avoid=()):
    """A fresh launcher path for one run: :data:`LAUNCHER_NAME` in a directory with a random
    128-bit name directly under :func:`temp_dir` (``avoid`` as it reads it). Nothing is made:
    :func:`write_launcher` makes it before each launch and resume, and :func:`remove_launcher`
    takes it away after."""
    return check_launcher(os.path.join(temp_dir(child_env, avoid),
                                       LAUNCHER_DIR_PREFIX + secrets.token_hex(16), LAUNCHER_NAME))


def launcher_text(launcher, runner):
    """The launcher's ``/bin/sh`` text: it sets :data:`exec_prompt.RUNNER_ENV` to its own path,
    for ``fence-run show``'s words, and execs ``runner`` by its absolute path with its
    arguments unchanged. Both are plain paths (:func:`check_launcher`,
    :meth:`ExecAdapter.fence_runner`), so single quotes hold each exactly."""
    for path in (launcher, runner):
        if not hr.is_plain_path(path):
            raise ExecRefused("%r is not a plain absolute path: no launcher is written" % path)
    return ("#!/bin/sh\n"
            "# adlc sprint-exec's fence-runner launcher for one exec run\n"
            "# (exec.fence_runner_launcher: temp): written before each launch and resume,\n"
            "# removed when each ends. It runs the toolkit's fence runner with its arguments\n"
            "# unchanged.\n"
            "%s='%s'\nexport %s\nexec '%s' \"$@\"\n"
            % (ep.RUNNER_ENV, launcher, ep.RUNNER_ENV, runner))


def _private_dir(path):
    """Whether ``path`` is a directory, not a link, owned by this user, with mode 0700."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    return (stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()
            and stat.S_IMODE(st.st_mode) == 0o700)


def write_launcher(launcher, runner, child_env, avoid=()):
    """Before a launch or resume: ``launcher`` (:func:`check_launcher`) written to exec
    ``runner``, the path :meth:`ExecAdapter.fence_runner` vetted, as :func:`launcher_text`
    spells it. Its directory must sit directly under :func:`temp_dir` of ``child_env`` (with
    ``avoid``), the harness's own: anywhere else the harness refuses every runner call. The
    directory is made, mode 0700, when absent; one that is there must be a directory, not a
    link, owned by this user with mode 0700. The file is a fresh temp file in it, mode 0700,
    renamed over the launcher, so a link or a file a session left there is replaced and never
    followed or written through. Any failure is :class:`ExecRefused` or ``OSError``."""
    check_launcher(launcher)
    folder = os.path.dirname(launcher)
    home = temp_dir(child_env, avoid)
    if os.path.dirname(folder) != home:
        raise ExecRefused("fence-runner launcher %s is not directly under the harness's temp "
                          "directory %s, where it would refuse every runner call: run with the "
                          "TMPDIR this run was started with" % (launcher, home))
    text = launcher_text(launcher, runner)
    try:
        os.mkdir(folder, 0o700)
    except FileExistsError:
        pass
    if not _private_dir(folder):
        raise ExecRefused("fence-runner launcher folder %s is not a directory of this user's "
                          "with mode 0700 (a link, another owner or a wider mode): nothing is "
                          "launched" % folder)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".launcher-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            os.fchmod(fh.fileno(), 0o700)
        os.replace(tmp, launcher)
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise
    return launcher


def remove_launcher(launcher):
    """``launcher``'s directory gone, best effort: True when it was removed. Only a path of
    :func:`check_launcher`'s shape whose directory is this user's, private and not a link is
    touched. Never raises."""
    try:
        folder = os.path.dirname(check_launcher(launcher))
    except ExecRefused:
        return False
    if not _private_dir(folder):
        return False
    shutil.rmtree(folder, ignore_errors=True)
    return not os.path.lexists(folder)


def _token_is(token, want):
    if len(want) == 2 and want[0] == "-" and want[1] != "-":
        return len(token) > 1 and token[0] == "-" and token[1] != "-" and want[1] in token[1:]
    return token == want


def local_destructive(argv):
    """Whether ``argv`` holds one of :data:`LOCAL_DESTRUCTIVE` as a run of whole tokens."""
    argv = [str(t) for t in argv]
    for move in LOCAL_DESTRUCTIVE:
        for i in range(len(argv) - len(move) + 1):
            if all(_token_is(argv[i + k], want) for k, want in enumerate(move)):
                return True
    return False


class ExecReport(object):
    """What the pre-flight reads from one exec-scope render (REQ-662 BR-3, BR-4).

    ``findings`` are the render's; ``report`` is the ``allowlist-fidelity`` report the run log
    carries; ``undeclared`` the findings ``accepted_fidelity`` does not declare at ``exec``;
    ``deny_unsupported`` a :data:`DenyUnsupported` per command the run has no deny for; and
    ``whole_tier`` the reason the whole deny tier is in it, or None."""
    __slots__ = ("findings", "report", "undeclared", "deny_unsupported", "whole_tier")

    def __init__(self, findings, report, undeclared, deny_unsupported, whole_tier):
        self.findings = findings
        self.report = report
        self.undeclared = undeclared
        self.deny_unsupported = deny_unsupported
        self.whole_tier = whole_tier


def _command_base(spelling):
    """The tokens a deny shares with any command of the same kind: `git push` for
    `git push --force`, `git -C` for `git -C * push -f`, `rm` for `rm -rf` (BUG-260)."""
    spelling = tuple(spelling)
    if len(spelling) > 1 and spelling[0] in _SUBCOMMAND_PROGRAMS:
        return spelling[:2]
    return spelling[:1]


class ExecRefused(ValueError):
    """A pre-flight refusal: nothing is launched."""


def _flatten_flag(token):
    return token.split("=", 1)[0] if token.startswith("-") else token


def forbidden_in(argv, forbidden):
    """The first forbidden spelling in ``argv``, or None.

    Compared token by token, so a rule element that merely contains ``--force``
    (``Bash(git push --force:*)``) is not a flag. ``--flag=value`` is split first, and
    a two-word entry matches two adjacent tokens.
    """
    tokens = []
    for tok in argv:
        tokens.append(_flatten_flag(tok))
        if tok.startswith("-") and "=" in tok:
            tokens.append(tok.split("=", 1)[1])
    for bad in forbidden:
        parts = bad.split()
        for i in range(len(tokens) - len(parts) + 1):
            if tokens[i:i + len(parts)] == parts:
                return bad
    return None


def refuse_forbidden(argv, forbidden):
    bad = forbidden_in(argv, forbidden)
    if bad:
        raise ExecRefused("%s is a forbidden flag: Rule B keeps one-way moves with the "
                          "orchestrator, so nothing is launched" % bad)


def _placeholder(token):
    """The placeholder ``token`` is, by name, or None for a literal token. A placeholder inside
    a longer token, or one the engine does not fill, refuses the launch (REQ-662 BR-2)."""
    found = _BRACED_RE.findall(token)
    if not found:
        return None
    if found != [token]:
        raise ExecRefused("template token %r holds a placeholder inside a longer token: a "
                          "placeholder is substituted only as a whole token (REQ-662 BR-2), so "
                          "nothing is launched" % token)
    name = token[1:-1]
    if name not in PLACEHOLDERS:
        raise ExecRefused("template token %s is not a placeholder the engine fills (%s), so "
                          "nothing is launched" % (token, ", ".join("{%s}" % p
                                                                     for p in PLACEHOLDERS)))
    return name


def _vet_value(name, value):
    """``value`` as the argv token for ``{name}``: one that can only be read as that value."""
    if not isinstance(value, str) or not value or value.startswith("-") or \
            _CONTROL_RE.search(value):
        raise ExecRefused("{%s} would be %r: an empty value, a control character or a leading "
                          "`-` would not read as one argument, so nothing is launched"
                          % (name, value))
    if name in _PATH_VALUES and not os.path.isabs(value):
        raise ExecRefused("{%s} would be %r, which is not an absolute path, so nothing is "
                          "launched" % (name, value))
    if name == "session_id" and not _SESSION_RE.match(value):
        raise ExecRefused("{session_id} would be %r, which is not a session id, so nothing is "
                          "launched" % (value,))
    return value


def substitute(template, values, partial=False):
    """``template`` with each placeholder replaced by its value in ``values`` (by name), as one
    whole token and never by a shell (REQ-662 BR-2). A value is never read for placeholders in
    turn. A placeholder with no value refuses, unless ``partial`` leaves it in place."""
    out = []
    for token in template:
        name = _placeholder(token)
        if name is None:
            out.append(token)
        elif values.get(name) is not None:
            out.append(_vet_value(name, values[name]))
        elif partial:
            out.append(token)
        else:
            raise ExecRefused("%s has no value at this launch, so the template cannot be "
                              "filled: nothing is launched" % token)
    return out


def _rules(kind, rules):
    """The renderer's ``kind`` rules, each one argument that cannot be read as a flag."""
    rules = list(rules)
    for rule in rules:
        if not isinstance(rule, str) or not rule or rule.startswith("-") or \
                _CONTROL_RE.search(rule):
            raise ExecRefused("closed world: %s rule %r is not one rule argument, so nothing is "
                              "launched (REQ-662 BR-16)" % (kind, rule))
    return rules


def _first_difference(argv, expected):
    for i, (got, want) in enumerate(zip(argv, expected)):
        if got != want:
            return "argv token %d is %r where the template allows %r" % (i, got, want)
    if len(argv) > len(expected):
        return "argv token %d, %r, is past everything the template allows" % (
            len(expected), argv[len(expected)])
    return "the argv stops at token %d where the template goes on with %r" % (
        len(argv), expected[len(argv)])


class ExecAdapter(object):
    """One harness's ``exec`` block, loaded and validated."""

    def __init__(self, adapter, toolkit=None):
        self.adapter = adapter
        self.toolkit = toolkit
        self.block = adapter.get("exec") or {}
        self.name = adapter["name"]
        self.binary = adapter["binary"]

    @property
    def strategy(self):
        return self.block["working_copy"]["strategy"]

    @property
    def output(self):
        """Where the harness's output holds each result field (REQ-662 ADR-6)."""
        return self.block["output"]

    @property
    def denial_continues(self):
        """Whether the harness carries on after a denial, so one blocks the run whatever the
        session claims (REQ-662 ADR-16)."""
        return ha.denial_continues(self.adapter)

    @property
    def fence_runner_env(self):
        """``admitted`` or ``refused`` (REQ-662 ADR-14)."""
        return ha.fence_runner_env(self.adapter)

    @property
    def fence_runner_launcher(self):
        """``none`` or ``temp`` (copilot-exec-manual.md fact 3): on ``temp`` a session calls the
        fence runner through the run's launcher under the temp directory (:func:`write_launcher`),
        which the allow and every runner line name."""
        return ha.fence_runner_launcher(self.adapter)

    @property
    def session_record(self):
        """Where the harness files each session's record and which field names the version
        that created it (REQ-738), or None when the adapter declares none and no launch's
        version is read after it."""
        return self.block.get("session_record")

    def template(self, name):
        """The ``launch`` or ``resume`` template: the whole argv after the binary, placeholders
        unfilled. An adapter with no ``resume`` cannot be resumed (REQ-659 BR-7)."""
        if name not in ("launch", "resume"):
            raise ExecRefused("%r is not a launch template" % (name,))
        tokens = self.block.get(name)
        if not tokens:
            raise ExecRefused("harness %s declares no %s, so %s is impossible on it"
                              % (self.name, name, name))
        return list(tokens)

    def resume_tokens(self, session_id):
        """The ``resume`` template with ``{session_id}`` substituted as one whole token
        (REQ-662 BR-2). Any other placeholder is left for :meth:`launch_argv` to fill."""
        return substitute(self.template("resume"), {"session_id": session_id}, partial=True)

    def check_templates(self):
        """Refuse a template no launch could fill (REQ-662 BR-2): a placeholder inside a longer
        token, one the engine does not fill, or ``{session_id}`` outside ``resume``."""
        for key in ("launch", "resume", "config_isolation"):
            for token in self.block.get(key) or []:
                if _placeholder(token) == "session_id" and key != "resume":
                    raise ExecRefused("exec.%s holds {session_id}, and only a resume has one: "
                                      "nothing is launched" % key)

    def operator_tokens(self, tokens):
        """The operator's --harness-flag tokens, each flag one ``exec.operator_flags`` names and
        each other token the value of the flag before it (REQ-662 ADR-7). Anything else refuses
        the launch: forbidding one flag at a time never converges (LESSON-663).

        A flag takes its value as the next token or after ``=``. A flag whose value is still
        owed when the tokens end, or a value that begins with ``-``, refuses: the engine's own
        tokens follow the operator's, so the harness would read one of them, or a flag, as that
        value."""
        declared = list(self.block.get("operator_flags") or [])
        out = []
        owed = None
        for token in tokens:
            token = str(token)
            if _CONTROL_RE.search(token):
                raise ExecRefused("--harness-flag %r holds a control character, so nothing is "
                                  "launched" % token)
            if owed is not None:
                if token.startswith("-"):
                    raise ExecRefused("--harness-flag %s takes a value, and %r begins with `-`, "
                                      "so it would read as a flag: nothing is launched"
                                      % (owed, token))
                owed = None
            elif token.startswith("-"):
                name, eq, value = token.partition("=")
                if name not in declared:
                    raise ExecRefused("--harness-flag %s is not in harness %s's operator_flags "
                                      "(%s), so nothing is launched (REQ-662 BR-16)"
                                      % (token, self.name, ", ".join(declared) or "none"))
                if eq and value.startswith("-"):
                    raise ExecRefused("--harness-flag %s takes a value, and %r begins with `-`, "
                                      "so it would read as a flag: nothing is launched"
                                      % (name, value))
                owed = None if eq else name
            else:
                raise ExecRefused("--harness-flag %r is neither an operator flag nor the value of "
                                  "the one before it, so nothing is launched" % token)
            out.append(token)
        if owed is not None:
            raise ExecRefused("--harness-flag %s ends the operator's flags with its value still "
                              "owed, so the harness would read the engine's next token as that "
                              "value: nothing is launched" % owed)
        return out

    @property
    def trust_grant(self):
        return self.block["trust_grant"]

    @property
    def can_resume(self):
        """Whether the adapter declares a ``resume`` template. Without one, resume is impossible
        (REQ-659 BR-7, REQ-662 BR-7)."""
        return bool(self.block.get("resume"))

    @property
    def close_out(self):
        """``resume`` or ``launch`` (REQ-662 ADR-32): how the close-out session starts. On
        ``launch`` it is a fresh launch in the close-out copy, needing no session id and no
        ``resume`` template."""
        return ha.close_out(self.adapter)

    @property
    def can_add_dir(self):
        """Whether the adapter declares an ``add_dir_flag``: a second writable directory beside
        the working copy. Without one a session writes its working copy alone, so the
        close-out's state file travels through it and a multi-repo run is refused (REQ-662
        ADR-7)."""
        return bool(self.block.get("add_dir_flag"))

    @property
    def forbidden(self):
        return list(dict.fromkeys(list(ENGINE_FORBIDDEN_FLAGS)
                                  + list(self.block.get("forbidden_flags", []))))

    @property
    def can_deny(self):
        return self.adapter["capabilities"].get("deny") == "yes"

    @property
    def delegate_supported(self):
        """Whether a delegated ``adlc-read`` fits in one shell call (REQ-662 BR-10). Anything
        but a declared ``supported`` reads as unsupported."""
        return (self.block.get("shell_timeout_s") or {}).get("delegate") == "supported"

    def spell(self, argv, exact=False, deny=False):
        """``argv`` as one rule: ``shell_rule``, or ``shell_rule_exact`` for an exact entry and
        for a spelling holding ``*`` (a token ending in ``*`` is its own wildcard, and a deny's
        glob ends in one, BUG-269).

        A block with no ``shell_rule_exact`` has no exact form (REQ-662 ADR-22, BR-4): its
        harness reads every rule as a word prefix. There an exact spelling, or one holding
        ``*``, is :class:`ExecRefused` naming the entry, never spelled as a prefix and never a
        ``KeyError``. The loader refuses such a block's glob ``engine_deny`` entries and exact
        extras; this refuses whatever else would reach the render. A render's exact routine
        entry never asks for it: at ``exec`` it is already a prefix, reported ``widened``."""
        text = " ".join(argv)
        glob = text.endswith("*") or (deny and "*" in text)
        if (exact or glob) and not self.block.get("shell_rule_exact"):
            raise ExecRefused(
                "%s entry `%s` needs the exact form (%s), and this harness has no exact form: "
                "harness %s declares no shell_rule_exact, and a prefix rule would not say what "
                "the entry says, so nothing is launched (REQ-662 ADR-22, BR-4)"
                % ("deny" if deny else "allow", text,
                   "it holds `*`" if glob else "an exact entry", self.name))
        if text.endswith("*"):
            # A token that ends in `*` is its own wildcard; `:*` after it would not parse.
            return self.block["shell_rule_exact"] % text
        if deny and "*" in text:
            # BUG-269: claude 2.1.316 matches no rule that holds a `*` and ends in `:*`, so
            # `Bash(git -C * push --force:*)` let the push run. A glob deny ends in a `*` of
            # its own, which matches the bare command and any arguments after it. Only a
            # deny: the same spelling on an allow would admit `--forcefoo` as well.
            return self.block["shell_rule_exact"] % (text + "*")
        template = self.block["shell_rule_exact"] if exact else self.block["shell_rule"]
        return template % text

    @property
    def has_matcher(self):
        """Whether ``exec_matcher`` models this harness's rule matching: its ``matcher`` is one
        of the loader's ``MODELLED_MATCHERS``. The census asks this property to decide whether a
        fence may route ``direct``, so the two cannot drift apart when a stage adds a
        ``matcher`` value. On ``matcher: none`` nothing models it (REQ-662 ADR-8)."""
        return self.block.get("matcher") in ha.MODELLED_MATCHERS

    def vet_extra(self, argv, entries, exact=False):
        """Refuse an extra allow that is a wildcard, an opener or wraps a deny (ADR-6).

        A deny is looked for in every form REQ-682 BR-2 names, through ``exec_matcher``,
        which judges a compound command one statement at a time as Claude does. On
        ``matcher: none`` nothing models how the harness matches a rule, so no extra allow can
        be vetted, and every one is refused (REQ-662 ADR-8).
        """
        if not self.has_matcher:
            raise ExecRefused("allow entry %r: harness %s declares matcher: none, so nothing "
                              "can vet an extra allow against the deny tier; allow_extra and "
                              "allow_extra_exact must be empty on it (REQ-662 ADR-8)"
                              % (" ".join(argv), self.name))
        gran = self.adapter["capabilities"]["allowlist_granularity"]
        for token in argv:
            if not _EXTRA_RE.match(token):
                raise ExecRefused("allow entry %r holds a token the engine will not spell: %r"
                                  % (" ".join(argv), token))
        if hr.forbidden_first_token(argv):
            raise ExecRefused("allow entry %r starts with a token that %s"
                              % (" ".join(argv), ha.first_token_problem(argv[0])))
        policy = em.Policy([self.spell(list(argv), exact)])
        for entry in entries:
            if entry["kind"] != "deny":
                continue
            for _shape, form in hr.deny_forms(entry["spelling"]):
                if hr.allow_matches(argv, exact, gran, form, exact):
                    raise ExecRefused("allow entry %r would wrap deny-tier `%s`"
                                      % (" ".join(argv), " ".join(form)))
            for shape, text in em.wrapped_forms(em._concrete(entry["spelling"])):
                if em.admits(policy, text):
                    raise ExecRefused("allow entry %r would wrap deny-tier `%s` (%s)"
                                      % (" ".join(argv), text, shape))
            # A prefix rule admits any tokens after it, so one that shares a command base
            # with a deny admits that deny's flags at a later position: `git push -u origin
            # <branch>:*` let `<branch> --force` and `<branch> main` through (BUG-260).
            base = _command_base(entry["spelling"])
            if not exact and tuple(argv[:len(base)]) == base:
                raise ExecRefused("allow entry %r shares the command base `%s` with deny-tier "
                                  "`%s`; list it as an exact entry instead"
                                  % (" ".join(argv), " ".join(base),
                                     " ".join(entry["spelling"])))

    def file_rules(self, write_roots=(), read_roots=()):
        """The file-tool rules, one set per root: never a bare file tool (BUG-265)."""
        rules = self.block.get("file_rules", {})
        out = []
        for kind, roots in (("write", write_roots), ("read", read_roots)):
            for given in roots:
                # Claude matches a file rule against the path as written, so a root reached
                # through a symlink (macOS's /var is /private/var) gets both spellings: they
                # name one directory, so neither widens the other.
                for root in dict.fromkeys([given, os.path.realpath(given or "x")]):
                    if (not _ROOT_RE.match(given or "") or not _ROOT_RE.match(root)
                            or "/../" in root + "/" or "/./" in root + "/"):
                        raise ExecRefused("file root %r is not a plain absolute path; it would "
                                          "widen a file rule" % (given,))
                    out += [rule.replace("{root}", root) for rule in rules.get(kind, [])]
        return list(dict.fromkeys(out))

    def fence_runner(self):
        """The fence runner's absolute path, resolved once from ToolkitRoot and vetted, or
        ``None`` when the adapter names none (REQ-682 ADR-8). A path that is not absolute,
        holds a character an unquoted prefix rule cannot match, is not a regular file, or
        leaves the root after ``realpath`` refuses the launch."""
        rel = self.block.get("fence_runner")
        if not rel:
            return None
        import toolkit_root
        root = os.path.realpath(self.toolkit or toolkit_root.toolkit_root())
        path = os.path.join(root, rel)
        real = os.path.realpath(path)
        if (not hr.is_plain_path(path) or not os.path.isfile(path) or os.path.islink(path)
                or os.path.commonpath([real, root]) != root):
            raise ExecRefused("fence runner %r is not a regular file under the toolkit root at "
                              "a path a prefix rule can match: nothing is launched" % path)
        return path

    def _render(self, result, exits=()):
        """The exec-scope render's entries and findings, with the probe result ``result``
        (REQ-662 ADR-3) and the run's own ``exits`` (REQ-726 BR-3). A render the probe forbids
        refuses the launch."""
        try:
            return hr.exec_entries(self.adapter, self.toolkit, result, exits)
        except hr.RenderError as exc:
            raise ExecRefused(str(exc))

    def _extras(self, branch, config_extra, entries):
        """Every extra allow as ``(argv, exact)``, each vetted against the deny tier: the
        adapter's ``allow_extra`` and ``allow_extra_exact``, then the project's."""
        out = []
        for key, exact in (("allow_extra", False), ("allow_extra_exact", True)):
            for argv in self.block.get(key, []):
                spelled = [t.replace("{branch}", branch) for t in argv]
                self.vet_extra(spelled, entries, exact=exact)
                out.append((spelled, exact))
        for argv in config_extra:
            self.vet_extra(list(argv), entries)
            out.append((list(argv), False))
        return out

    def _runner(self, entries, launcher=None):
        """The path the fence-runner allow names: :meth:`fence_runner`, vetted on every call,
        or ``launcher``, the run's launcher, on a block declaring ``fence_runner_launcher:
        temp``. Without a launcher such a block names the runner itself: the pre-flight's
        render and the census, which ``fence-run`` recomputes knowing no launcher, read that."""
        runner = self.fence_runner()
        if runner and launcher is not None:
            if self.fence_runner_launcher != "temp":
                raise ExecRefused("harness %s declares no fence_runner_launcher: temp, so no "
                                  "launcher stands for its fence runner" % self.name)
            runner = check_launcher(launcher)
        if runner and self.has_matcher:
            # On matcher: none nothing can vet the runner allow further: it is admitted by the
            # path fence_runner() vetted, and the reach audit bounds what it runs (REQ-682).
            self.vet_extra([runner], entries)
        return runner

    def tiers(self, branch, config_extra=(), write_roots=(), read_roots=(), result=None,
              launcher=None):
        """``(allow, deny)``: the rules of the tiers the engine spells itself (BR-8, ADR-6),
        each tier on a :data:`TIER_RENDERS` form.

        The file tools reach only ``write_roots`` (read and write) and ``read_roots`` (read):
        every repo's working copy and ToolkitRoot at a launch (BUG-265). A fence runs through
        the fence runner, admitted by its one absolute path (REQ-682 ADR-1), or by the run's
        ``launcher`` on ``fence_runner_launcher: temp`` (:meth:`_runner`). ``result`` is the
        REQ-664 result file, read from ToolkitRoot: only a valid ``deny_under_allow`` pass in
        it restores a wrapper allow (REQ-662 ADR-3).

        Under ``flags`` the tiers travel as flag pairs, and under ``settings`` in the engine's
        settings document only (:meth:`settings_document`, REQ-662 ADR-22): the same rules
        either way, and :meth:`launch_argv` adds a flag pair for ``flags`` alone. A tier the
        adapter renders to a file travels in :meth:`rule_files`' text instead: on
        ``allow_render: file`` the allow list is empty, and the deny list is empty unless
        ``deny_render`` is ``flags``. Every extra allow is still vetted.
        """
        entries, _findings = self._render(result)
        extras = self._extras(branch, config_extra, entries)
        runner = self._runner(entries, launcher)
        allow, deny = [], []
        if self.block.get("allow_render") in TIER_RENDERS:
            allow = list(self.block.get("allow_tools", []))
            allow += self.file_rules(write_roots, read_roots)
            if runner:
                allow.append(self.spell([runner]))
            allow += [self.spell(entry["spelling"], entry.get("exact", False))
                      for entry in entries if entry["kind"] == "allow"]
            allow += [self.spell(argv, exact=exact) for argv, exact in extras]
        if self.can_deny and self.block.get("deny_render") in TIER_RENDERS:
            deny = [self.spell(entry["spelling"], deny=True)
                    for entry in entries if entry["kind"] == "deny"]
        return list(dict.fromkeys(allow)), list(dict.fromkeys(deny))

    def rule_files(self, branch, config_extra=(), result=None, exits=(), launcher=None):
        """The text of the files this adapter's rules travel in, a
        ``harness_render.ExecFiles`` (REQ-662 ADR-3), or None when both tiers are flags.
        Rendered, never written: the engine writes and checksums them for the run.

        The fence-runner allow is the path :meth:`fence_runner` vets, or the run's ``launcher``
        (:meth:`_runner`), and an extra allow is
        vetted as :meth:`tiers` vets it, so the two forms refuse the same launches. ``exits``
        are the run's own exits beside ``exec.exits``, ``{command, reason}`` entries: on a
        sandboxing harness a run that cannot commit inside the sandbox passes ``git add`` and
        ``git commit`` here, and they keep their allows (REQ-726 BR-3, ADR-4)."""
        if "file" not in (self.block.get("allow_render"), self.block.get("deny_render")):
            return None
        entries, _findings = self._render(result, exits)
        extras = self._extras(branch, config_extra, entries)
        values = {"fence_runner": self._runner(entries, launcher), "allow_extra": extras,
                  "exits": list(exits or ())}
        try:
            return hr.render_exec_files(self.adapter, self.toolkit, result, values)
        except hr.RenderError as exc:
            raise ExecRefused(str(exc))

    def exec_report(self, result=None, verdict=None, allow_unverified=False, exits=()):
        """What the pre-flight judges of the exec-scope render (REQ-662 BR-3, BR-4), an
        :class:`ExecReport`.

        The findings are compared with ``accepted_fidelity`` at ``exec``. Each deny-tier or
        ``engine_deny`` command the render has no deny for is ``deny_unsupported``, and under
        ``allow_unverified`` with ``verdict`` (``exec_verify.Verdict``) unverified and its
        ``ask-tier-deny`` reading not ``pass`` every one is: no deny was measured to hold.

        On a sandboxing harness each routine command that is neither the fence runner nor an
        exit (``exec.exits`` and the run's own ``exits``) is a ``sandboxed`` finding, listed in
        the report with its count, and declared by that one rule (REQ-726 BR-11)."""
        _entries, findings = self._render(result, exits)
        undeclared = hr.exec_undeclared(self.adapter, findings)
        report = hr.exec_fidelity_report(self.adapter, findings, undeclared)
        reasons = []
        for f in findings:
            if f.verdict == "deny-unsupported":
                reasons.append((f.entry, f.command, f.detail or "no deny spelling"))
        whole = None
        if allow_unverified and verdict is not None and not verdict.verified:
            reading = verdict.readings.get("ask-tier-deny", "missing")
            if reading != "pass":
                whole = ("--allow-unverified, and ask-tier-deny reads %s, so no deny is measured "
                         "to hold" % reading)
                perms = ha.load_permissions(ha.permissions_path(self.toolkit))
                reasons = [(did, " ".join(dcmd), whole)
                           for did, dcmd, _m in hr.deny_commands(self.adapter, perms, "exec")]
        out, seen = [], set()
        for entry, command, reason in reasons:
            if (entry, command) in seen:
                continue
            seen.add((entry, command))
            out.append(DenyUnsupported(entry, command, reason,
                                       local_destructive(command.split(" "))))
        return ExecReport(findings, report, undeclared, out, whole)

    def launch_argv(self, binary, allow, deny, resume=None, extra=(), add_dir=None,
                    settings=None, values=None):
        """The whole argv, built from the adapter's templates and checked closed-world before it
        is returned (REQ-662 ADR-7). The prompt is on stdin, so nothing positional follows.

        ``resume`` is a session id: the ``resume`` template runs in place of ``launch``.
        ``extra`` is the operator's --harness-flag tokens. ``settings`` is the engine's settings
        file, and with it the ``config_isolation`` tokens follow. ``values`` fills the other
        placeholders by name: ``worktree``, ``last_message`` and ``branch``."""
        extra = [str(tok) for tok in extra]
        refuse_forbidden(extra, self.forbidden)
        template = "resume" if resume else "launch"
        vals = dict(values or {})
        if resume:
            vals["session_id"] = resume
        if settings is not None:
            vals["settings"] = settings
        argv = [binary] + substitute(self.template(template), vals) + extra
        if settings is not None:
            argv += substitute(self.block.get("config_isolation", []), vals)
        if add_dir:
            if not self.block.get("add_dir_flag"):
                raise ExecRefused("harness %s declares no add_dir_flag, so a second directory "
                                  "cannot be added" % self.name)
            argv += [self.block["add_dir_flag"], add_dir]
        if self.block["allow_render"] == "flags":
            argv += [self.block["allow_flag"]] + list(allow)
        if deny and self.can_deny and self.block["deny_render"] == "flags":
            argv += [self.block["deny_flag"]] + list(deny)
        refuse_forbidden(argv, self.forbidden)
        pairs = {"operator": extra, "isolation": settings is not None, "add_dir": add_dir,
                 "allow": list(allow), "deny": list(deny)}
        return self.closed_world(argv, template, pairs, vals)

    def expected_argv(self, binary, template, pairs, values=None):
        """What ``template`` allows with ``pairs`` added, rebuilt from the adapter's own
        declaration (REQ-662 ADR-7): the one argv :meth:`closed_world` accepts.

        ``pairs`` holds the additions, each under the flag the adapter declares and in this
        order: ``operator`` (--harness-flag tokens, each flag in ``operator_flags``),
        ``isolation`` (true adds ``config_isolation``), ``add_dir`` (a path after
        ``add_dir_flag``), and ``allow`` and ``deny`` (the renderer's rules after ``allow_flag``
        and ``deny_flag``, each only where that tier renders as flags). Under ``settings`` the
        rules are in the settings document alone, so the argv holds no rule token and any one
        appended differs from this (REQ-662 ADR-22)."""
        unknown = sorted(set(pairs) - set(ADDITIONS))
        if unknown:
            raise ExecRefused("closed world: %s is not an addition a launch makes (%s)"
                              % (", ".join(unknown), ", ".join(ADDITIONS)))
        vals = values or {}
        out = [binary] + substitute(self.template(template), vals)
        out += self.operator_tokens(pairs.get("operator") or ())
        if pairs.get("isolation"):
            out += substitute(self.block.get("config_isolation", []), vals)
        if pairs.get("add_dir"):
            if not self.block.get("add_dir_flag"):
                raise ExecRefused("closed world: harness %s declares no add_dir_flag"
                                  % self.name)
            out += [self.block["add_dir_flag"], _vet_value("add_dir", pairs["add_dir"])]
        if self.block["allow_render"] == "flags":
            out += [self.block["allow_flag"]] + _rules("allow", pairs.get("allow") or ())
        deny = pairs.get("deny") or ()
        if deny and self.can_deny and self.block["deny_render"] == "flags":
            out += [self.block["deny_flag"]] + _rules("deny", deny)
        return out

    def closed_world(self, argv, template, pairs, values=None):
        """``argv`` when it is exactly :meth:`expected_argv`, or :class:`ExecRefused` naming the
        first token that differs (REQ-662 BR-16, ADR-7). One extra, one changed or one
        reordered token refuses the launch or the resume; ``forbidden_flags`` stays the lint
        backstop."""
        argv = list(argv)
        if not argv:
            raise ExecRefused("closed world: the argv is empty, so nothing is launched")
        expected = self.expected_argv(argv[0], template, pairs, values)
        if argv != expected:
            raise ExecRefused("closed world: %s, so nothing is launched (REQ-662 BR-16)"
                              % _first_difference(argv, expected))
        return argv

    def isolation_flags(self, settings_path):
        """The ``config_isolation`` tokens with ``{settings}`` filled as one whole token."""
        return substitute(self.block.get("config_isolation", []), {"settings": settings_path},
                          partial=True)

    def isolation_available(self, help_text):
        """Whether ``<binary> --help`` lists every config-isolation flag (BR-25)."""
        wanted = self.block.get("config_isolation_help", [])
        return bool(wanted) and all(re.search(r"(^|\s)%s(\s|,|$)" % re.escape(flag), help_text,
                                              re.M) for flag in wanted)

    def settings_document(self, allow, deny):
        """The orchestrator-written settings file: the block's ``settings_values`` first
        (REQ-662 ADR-32), then both tiers, and no hooks (BR-25)."""
        keys = self.block.get("settings_keys", {})
        doc = ha.settings_values(self.adapter)
        for name, values in (("allow", allow), ("deny", deny)):
            path = keys.get(name)
            if not path:
                continue
            node = doc
            for part in path[:-1]:
                node = node.setdefault(part, {})
            node[path[-1]] = list(values)
        return doc

    def pinned_env(self, environ):
        """``environ`` with the adapter's ``env_set`` values over it, for a call the engine makes
        to the binary outside a launch (its ``--help``), so that call cannot start what the
        values pin off, such as a self-update after the version was verified (REQ-662 ADR-23).
        A value naming an engine variable is not set, as in :meth:`child_env`."""
        env = dict(environ)
        env.update({k: v for k, v in (self.block.get("env_set") or {}).items()
                    if not ha.engine_env(k)})
        return env

    def child_env(self, environ, req, scoped_token, gh_config_dir, shared):
        """Exactly the adapter's list, plus what the orchestrator sets (BR-22): the adapter's
        ``env_set`` values (REQ-662 ADR-12), then the run, the child's forge credentials, and
        the delegation opt-out on a short shell timeout. ``env_set`` comes after the copy and
        before the engine's own variables, and names none of them (``ha.ENGINE_ENV``: the
        loader refuses one, and one that got here is not set)."""
        names = list(self.block["env_passthrough"]) + list(self.block.get("auth_env", []))
        env = {k: environ[k] for k in names if k in environ}
        env.update({k: v for k, v in (self.block.get("env_set") or {}).items()
                    if not ha.engine_env(k)})
        env["ADLC_EXEC_RUN"] = req
        if not self.delegate_supported:
            # A delegated adlc-read would time out mid-call, so each delegation step takes its
            # documented fallback through the gate (`disabled-via-env`) (REQ-662 BR-10).
            env["ADLC_DISABLE_DELEGATE"] = "1"
        if shared:
            token = environ.get("GH_TOKEN")
            if token:
                env["GH_TOKEN"] = token
        else:
            env["GH_CONFIG_DIR"] = gh_config_dir
            env["GH_TOKEN"] = scoped_token
        return env

    def parse_result(self, text, last_message=None):
        """The harness's result, normalized; every value still data (BR-17), never an
        instruction.

        Read through ``output`` (REQ-662 ADR-6). ``text`` is the run's stdout. Under
        ``source: file``, ``last_message`` is the text of the ``{last_message}`` file the launch
        named, or None when the harness wrote none. ``format: json`` is one result object, or
        the last line that is one; each field is a key path into it. ``format: jsonl-stream``
        is one event per line; each field is ``{event, key}``, read from the first event of
        that type where the key is set for ``session_id`` and from the last one for every
        other field.

        ``error`` is the parser's message when the output is not what the adapter declares
        (REQ-662 BR-6): no result object, a line that is not a JSON event, a stream cut short
        (its last line cut, or no ``terminal_event`` event), or an empty final message.
        Whatever did parse is still returned. A missing session id is not a parse failure: it
        makes resume impossible (BR-7). ``terminal_event`` is indexed, never defaulted: the
        loader requires it under ``jsonl-stream``, and a stream block without it raises
        ``KeyError`` here rather than reading a stream cut between two lines as complete.

        A stream may end instead with the optional ``failed_event``, the harness ending the
        turn itself (BUG-309, Codex's ``turn.failed``). It is whole; the last of the two events
        decides ``is_error``, true on the failed one and false on the terminal one, and a
        failed turn's empty final message is no parse failure, since the agent left none. A
        missing last-message file still is. ``harness_error`` is the ``error_message`` field,
        the harness's own words, read from what the harness wrote and never from the model's
        final message (LESSON-847); None when the adapter declares none or it is not text.

        Under ``jsonl-stream`` a ``denials`` field with ``match`` is a collector (REQ-662
        ADR-16): every event of its type whose value at its key holds one of the substrings is
        a denial, ``{message, command}`` (:func:`_collect_denials`), wherever it stands in the
        stream. ``sandboxed`` counts the records whose ``toolTelemetry`` says the call ran in
        the harness's sandbox (:func:`_sandbox_count`, REQ-662 ADR-14): read only where
        ``output.sandboxed`` points, the harness's own tool record, when the block declares it.

        Under ``format: json`` an ``output.status`` (``{key, ok}``, REQ-662 ADR-23) is the
        harness's own word on the turn: a result object whose value at ``key`` is anything but
        ``ok``, or absent, is a parse failure (:func:`_status_problem`), ``is_error`` is true,
        and ``harness_error`` is still its ``error_message``. So exit ``0`` is ``ok`` only with
        that status and a non-empty final message. A block without it reads as before."""
        spec = self.output
        out = {"present": False, "session_id": None, "is_error": None, "num_turns": None,
               "text": "", "cost": None, "denials": [], "error": None, "harness_error": None,
               "sandboxed": 0}
        failed_turn = False
        bad_status = False
        text = text or ""
        if spec["format"] == "json":
            doc = _json_result(text)
            error = None if doc is not None else "stdout holds no JSON result object"
            out["present"] = doc is not None
            records = [doc] if doc is not None else []
            if doc is not None and spec.get("status"):
                error = _status_problem(doc, spec["status"])
                bad_status = error is not None

            def field(key, first=False, text=False):
                return _at(doc, spec.get(key)) if doc is not None else None
        else:
            failed = spec.get("failed_event")
            events, error = _jsonl_events(text, spec["terminal_event"], failed)
            out["present"] = bool(events)
            records = events

            def field(key, first=False, text=False):
                return _pick(events, spec.get(key), first, text)
            if failed and error is None:
                # The last turn's end decides: a stream whole on either event has one.
                last = [e["type"] for e in events if e["type"] in (spec["terminal_event"],
                                                                   failed)][-1]
                failed_turn = last == failed
        sid = field("session_id", first=True)
        if isinstance(sid, str) and _SESSION_RE.match(sid):
            out["session_id"] = sid
        out["is_error"] = field("is_error")
        if spec.get("failed_event") and error is None:
            out["is_error"] = True if failed_turn else (out["is_error"] or False)
        if spec["format"] == "json" and spec.get("status") and out["present"]:
            out["is_error"] = True if bad_status else (out["is_error"] or False)
        said = field("error_message")
        if spec.get("failed_event") and not failed_turn:
            said = None  # an earlier turn's failure says nothing about the last turn's end
        out["harness_error"] = said if isinstance(said, str) and said.strip() else None
        turns = field("num_turns")
        out["num_turns"] = turns if isinstance(turns, int) else None
        if spec["source"] == "file":
            body = last_message
            if body is None and error is None:
                error = "the harness wrote no last-message file"
        else:
            body = field("final_message", text=True)
        out["text"] = body if isinstance(body, str) else ""
        if error is None and not out["text"].strip() and not failed_turn:
            error = "the final message is empty"
        cost = field("cost")
        out["cost"] = cost if isinstance(cost, (int, float)) else None
        collector = spec.get("denials")
        if spec["format"] == "jsonl-stream" and isinstance(collector, dict) \
                and "match" in collector:
            out["denials"] = _collect_denials(records, collector)
        else:
            denied = field("denials")
            if isinstance(denied, list):
                out["denials"] = denied
        out["sandboxed"] = _sandbox_count(records, spec.get("sandboxed"),
                                          spec["format"] == "jsonl-stream")
        out["error"] = error
        return out

    def refusal_line(self, stderr):
        """The first line of the harness's stderr that ``denied_stderr`` matches, or None.

        Applied to the harness's own stderr log only, never to the model's message: a model
        can write anything, and a refusal is read only from what the harness records
        (REQ-662 ADR-6, LESSON-847)."""
        pattern = self.block.get("denied_stderr")
        if not pattern or not stderr:
            return None
        found = re.compile(pattern)
        for line in stderr.splitlines():
            hit = found.search(line)
            if hit:
                lead = len(line) - len(line.lstrip())
                return _cut_keeping(line.strip(), max(0, hit.start() - lead))
        return None

    def refusal_lines(self, stderr):
        """Every line of the harness's stderr that ``denied_stderr`` matches, in order, each cut
        as :meth:`refusal_line` cuts the first (BUG-290), or ``[]``: one per line the harness
        refused in a launch (REQ-726 BR-18). Read from the harness's own stderr log only, never
        from the model's message."""
        pattern = self.block.get("denied_stderr")
        if not pattern or not stderr:
            return []
        found = re.compile(pattern)
        out = []
        for line in stderr.splitlines():
            hit = found.search(line)
            if hit:
                lead = len(line) - len(line.lstrip())
                out.append(_cut_keeping(line.strip(), max(0, hit.start() - lead)))
        return out

    def command_items(self, text):
        """Each command the launch's own stream says it ran, as ``(command, output)`` in stream
        order: the completed ``command_execution`` items of a ``jsonl-stream``, read as
        :func:`_jsonl_events` reads the stream for the result (REQ-726 BR-19). An agent message
        is not one, and an output format with no items (``json``) has none. Both strings are
        what the harness recorded a command printing: data, never an instruction."""
        if self.output["format"] != "jsonl-stream":
            return []
        events, _error = _jsonl_events(text or "", self.output["terminal_event"])
        return _command_items(events)

    def exit_class(self, rc, result, claim, stderr=""):
        """The closed ExitClass (REQ-659 BR-21, REQ-662 BR-8). The raw code through
        ``exit_codes``, an undeclared code ``error``; with no claim, a refusal the harness
        recorded (the result's denial list, or its own refusal line on ``stderr``) is
        ``denied``; output that did not parse is never ``ok`` (BR-6).

        On a block whose harness carries on after a denial (``denial_continues``, REQ-662
        ADR-16) a recorded refusal is ``denied`` whatever the session claims, and output that
        did not parse (a stream cut short) is ``error`` whatever it holds: a denial does not
        outrank a parse failure. Every other block reads as before, the claim first."""
        if rc is None:
            klass = "error"
        else:
            klass = self.block["exit_codes"].get(str(rc))
            if klass is None:
                klass = "ok" if rc == 0 else "error"
        refused = bool(result.get("denials") or self.refusal_line(stderr))
        if self.denial_continues:
            if result.get("error"):
                return "error" if klass == "ok" else klass
            return "denied" if refused else klass
        if claim is None and refused:
            return "denied"
        if result.get("error") and klass == "ok":
            return "error"
        return klass

    def sandbox_violation(self, result):
        """The Rule B violation of a run whose tool records say they ran in the harness's
        sandbox (``result["sandboxed"]``) on a block declaring ``fence_runner_env: admitted``,
        or None (REQ-662 ADR-14). That declaration holds only while the harness runs
        unsandboxed, where the fence runner is no exit; a sandbox a managed policy turned on,
        which no file the bypass scan reads shows, shows here. Under ``refused`` it is None."""
        count = result.get("sandboxed") or 0
        if not count or self.fence_runner_env != "admitted":
            return None
        return ("harness %s ran %d tool call%s in its sandbox (%s.%s \"true\" in its records), "
                "and its block declares fence_runner_env: admitted, which holds only while it "
                "runs unsandboxed (REQ-662 ADR-14)"
                % (self.name, count, "" if count == 1 else "s", TELEMETRY_KEY,
                   SANDBOX_APPLIED_KEY))

    def exit_denied(self, rc):
        """Whether ``exit_codes`` maps the raw exit code ``rc`` to ``denied``: False for no
        code (``None``) and for a code the adapter does not declare."""
        if rc is None:
            return False
        return (self.block.get("exit_codes") or {}).get(str(rc)) == "denied"


def _cut_keeping(line, start, limit=300, keep=200):
    """``line`` within ``limit`` characters, with the ``keep`` characters from ``start`` in it.

    A refusal line quotes the whole command before the harness's own words, so a cut from the
    left can end before them: launch 9's line is 397 characters and `rejected:` starts at 336
    (BUG-290). When the kept part already fits the plain cut, the plain cut is returned."""
    kept = line[start:start + keep]
    if start + len(kept) <= limit:
        return line[:limit]
    return line[:limit - len(kept) - 3] + " … " + kept


def _lines(text):
    """``text`` cut at each ``\\n`` and nowhere else, one trailing ``\\r`` stripped from each
    line; a final ``\\n`` ends the last line and starts no empty one. ``str.splitlines`` also
    cuts at U+0085, U+2028 and U+2029, which a JSON writer may leave raw inside a string, so
    one of them in the model's message would cut an event in two (REQ-662 BR-6)."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def _json_result(text):
    """The one JSON result object in ``text``, or the last line that is one, or None."""
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        for line in reversed(_lines(text)):
            try:
                parsed = json.loads(line)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return None


def _jsonl_events(text, terminal, failed=None):
    """``(events, error)``: each line of a JSONL stream as an event (a JSON object with a
    ``type``), and the parser's message when the stream is not one. A line ends at ``\\n``
    only (:func:`_lines`), and blank lines are skipped. A last line with no newline that does
    not parse was cut, and a stream with no event of type ``terminal`` (the adapter's
    ``output.terminal_event``), nor of type ``failed`` (its optional ``output.failed_event``,
    BUG-309), was cut short. The events read before an error are kept."""
    if not text.strip():
        return [], "stdout is empty: the harness printed no event stream"
    lines = _lines(text)
    whole = text.endswith("\n")
    events = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            if number == len(lines) and not whole:
                return events, "the stream's last line is cut (line %d is not JSON and ends " \
                               "with no newline): the stream was truncated" % number
            return events, "stdout line %d is not JSON: the output is not the jsonl-stream " \
                           "the adapter declares" % number
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            return events, "stdout line %d is not an event (a JSON object with a type)" % number
        events.append(event)
    if not any(event["type"] in (terminal, failed) for event in events):
        return events, "the stream has no %s event: it was truncated" % terminal
    return events, None


def _command_items(events):
    """``(command, output)`` for each ``item.completed`` event of :func:`_jsonl_events` whose
    item is a ``command_execution``, in stream order: its ``command`` and its
    ``aggregated_output``, each ``""`` when it is not a string. A failed command can leave no
    item at all (``codex-exec-manual.md``, fact 12), so these are a lower bound on what ran."""
    out = []
    for event in events:
        item = event.get("item")
        if event.get("type") != "item.completed" or not isinstance(item, dict) \
                or item.get("type") != "command_execution":
            continue
        command, output = item.get("command"), item.get("aggregated_output")
        out.append((command if isinstance(command, str) else "",
                    output if isinstance(output, str) else ""))
    return out


#: Beside a stream's final-message text, the list of tool calls the same message requests
#: (Copilot's ``assistant.message`` ``data.toolRequests``): a message whose text is empty and
#: that requests a call is a step of the turn, not its last word.
TOOL_REQUESTS_KEY = "toolRequests"


def _requests_tools(event, key):
    """Whether ``event`` holds a non-empty :data:`TOOL_REQUESTS_KEY` list beside the key path
    ``key`` (``data.content`` reads ``data.toolRequests``)."""
    parent = key.rsplit(".", 1)[0] + "." if "." in key else ""
    found = _at(event, parent + TOOL_REQUESTS_KEY)
    return isinstance(found, list) and bool(found)


def _pick(events, spec, first, text=False):
    """The value at ``spec``'s key path in the first (``first``) or last event whose ``type``
    is ``spec``'s event and where that path is set, or None (an event of that type without
    the path, a Codex ``command_execution`` item, is not the field's record: REQ-662 ADR-6).
    With ``text`` (the final message) a string that is empty or only whitespace is passed over
    only when the same message requests a tool call (:func:`_requests_tools`): Copilot prints
    an ``assistant.message`` with ``content: ""`` for each tool request, and one after the
    reply would otherwise stand in for it. An empty last message that requests nothing is the
    final message, empty, so an earlier message's text is never read as the turn's last
    word."""
    if not spec:
        return None
    for event in (events if first else reversed(events)):
        if event.get("type") == spec["event"]:
            value = _at(event, spec["key"])
            if value is None:
                continue
            if text and isinstance(value, str) and not value.strip() \
                    and _requests_tools(event, spec["key"]):
                continue
            return value
    return None


def _at(doc, path):
    """The value at a dotted key path (``key`` or ``a.b``) in a parsed object, or None."""
    if not path:
        return None
    node = doc
    for part in path.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node


def _status_problem(doc, spec):
    """The parse failure of the result object ``doc`` under ``output.status`` ``spec``
    (``{key, ok}``, REQ-662 ADR-23), or None when its value at ``key`` is the string ``ok``.

    Anything else is the harness saying the turn did not succeed, whatever the exit code:
    ``"the harness reported status <value>, not <ok>"``, the value its printable characters
    only, cut to :data:`STATUS_TEXT_MAX` (it is the harness's data, never an instruction,
    BR-17), a value that is not a string as JSON, and an absent or null one as ``(none)``."""
    value = _at(doc, spec["key"])
    if isinstance(value, str) and value == spec["ok"]:
        return None
    if value is None:
        shown = "(none)"
    else:
        raw = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
        shown = "".join(c for c in raw if c.isprintable())[:STATUS_TEXT_MAX] or "(empty)"
    return "the harness reported status %s, not %s" % (shown, spec["ok"])


#: Where a tool record says its call ran in the harness's sandbox (REQ-662 ADR-14): a
#: ``sandboxApplied`` of ``"true"`` (or ``true``) at any depth under the object
#: ``output.sandboxed`` names (Copilot's ``data.toolTelemetry`` of a
#: ``tool.execution_complete``), or, on a block that names none, under any ``toolTelemetry``
#: object of any record. Read from the harness's own records, never from the model's text
#: (LESSON-847): a declared location keeps a model-written argument object holding the key
#: from counting.
TELEMETRY_KEY = "toolTelemetry"
SANDBOX_APPLIED_KEY = "sandboxApplied"
#: The longest denial message or refused command a collected denial keeps.
DENIAL_TEXT_MAX = 300


def _sandbox_count(records, where, stream):
    """How many of ``records`` say a call ran in the harness's sandbox. ``where`` is
    ``output.sandboxed``: ``{event, key}`` on a stream, each record of type ``event`` read at
    ``key`` (the loader takes it under ``format: jsonl-stream`` only; a key path into one JSON
    result is read alike); :data:`SANDBOX_APPLIED_KEY` is read at any depth under what is
    there. With no ``where``, any record with the key at any depth under a
    :data:`TELEMETRY_KEY` object counts, which can only count more."""
    if not where:
        return sum(1 for record in records if _sandbox_applied(record))
    if stream:
        nodes = [_at(record, where["key"]) for record in records
                 if record.get("type") == where["event"]]
    else:
        nodes = [_at(record, where) for record in records]
    return sum(1 for node in nodes if _sandbox_applied(node, True))


def _sandbox_applied(record, under=False):
    """Whether ``record``, one parsed event or result, says a call ran in the harness's
    sandbox (:data:`SANDBOX_APPLIED_KEY` under :data:`TELEMETRY_KEY`, or anywhere in it when
    ``under``: ``record`` is then the telemetry object itself). Walked without recursion, so no
    nesting the parser accepted can stop the walk."""
    stack = [(record, under)]
    while stack:
        node, under = stack.pop()
        if isinstance(node, dict):
            for key, value in node.items():
                if under and key == SANDBOX_APPLIED_KEY and (value is True or value == "true"):
                    return True
                stack.append((value, under or key == TELEMETRY_KEY))
        elif isinstance(node, list):
            stack.extend((value, under) for value in node)
    return False


def _collect_denials(events, spec):
    """REQ-662 ADR-16: each event of type ``spec["event"]`` whose value at ``spec["key"]`` is a
    string holding one of ``spec["match"]``, as ``{message, command}``: the harness's own
    words, and the command it refused where ``spec["command"]`` says it is read
    (:func:`_request_command`), each cut to :data:`DENIAL_TEXT_MAX`. Read from every such
    event, in stream order: a harness that carries on after a denial records it mid-stream. A
    failed record whose value matches no substring is no denial."""
    out = []
    for index, event in enumerate(events):
        if event.get("type") != spec["event"]:
            continue
        said = _at(event, spec["key"])
        if not isinstance(said, str) or not any(m in said for m in spec["match"]):
            continue
        denial = {"message": said[:DENIAL_TEXT_MAX]}
        command = _request_command(events, index, spec["command"]) \
            if isinstance(spec.get("command"), dict) else None
        if command is not None:
            denial["command"] = command
        out.append(denial)
    return out


def _request_command(events, index, spec):
    """The command the denial ``events[index]`` refused, as ``output.denials.command``
    declares (``{event, key, join}``): the string at ``key`` in the latest event of type
    ``event``, the denial itself included, whose value at ``join`` equals the denial's, or in
    the denial itself when ``join`` is left out. None when no such event holds one, and when
    the denial's own join value is missing, empty or not a scalar: an empty id never names a
    request, so it never joins to a request whose id is empty too. Only events before the
    denial are read, so a request printed after it is never the one it refused."""
    denial = events[index]
    join = spec.get("join")
    if join is None:
        request = denial if denial.get("type") == spec["event"] else None
    else:
        want = _at(denial, join)
        if want is None or isinstance(want, (dict, list, bool)) or \
                (isinstance(want, str) and not want.strip()):
            return None
        request = next((event for event in reversed(events[:index + 1])
                        if event.get("type") == spec["event"] and _at(event, join) == want),
                       None)
    value = _at(request, spec["key"]) if request is not None else None
    return value[:DENIAL_TEXT_MAX] if isinstance(value, str) else None


def terminal_claim(text):
    """The tag on the report's first line, or None. Line two carries a chore PR."""
    first = (text or "").strip().split("\n", 1)[0]
    match = _CLAIM_RE.match(first)
    return match.group(1) if match else None


def load(name, toolkit=None, adapter_path=None):
    """The ``ExecAdapter`` for ``name``, or :class:`ExecRefused` (BR-3)."""
    try:
        adapter = ha.resolve_adapter(name, adapter_path, toolkit)
    except ha.AdapterNotShipped as exc:
        raise ExecRefused("no adapter ships for %s yet: %s" % (name, exc))
    except ha.AdapterError as exc:
        raise ExecRefused(str(exc))
    if "exec_schema_version" not in (adapter.get("exec") or {}):
        staged = staged_harnesses(toolkit)
        raise ExecRefused("harness %s has no exec block yet (%s ships one harness per stage; %s)"
                          % (name, EXEC_ADAPTERS_REQ,
                             "%s %s staged" % (", ".join(staged),
                                               "is" if len(staged) == 1 else "are")
                             if staged else "none is staged yet"))
    return ExecAdapter(adapter, toolkit)


def staged_harnesses(toolkit=None):
    """The shipped adapters a stage of :data:`EXEC_ADAPTERS_REQ` has given an exec block, in
    ``adlc harness detect`` order: an exec block under ``verification: probes``. A block under
    ``verification: recorded`` stands on REQ-659's evidence, not on a stage (REQ-662 BR-1), and
    an adapter that does not load is left out of what is only a message."""
    out = []
    for path in ha.shipped_adapter_paths(toolkit):
        try:
            block = ha.load_adapter(path, toolkit=toolkit).get("exec") or {}
        except ha.AdapterError:
            continue
        if "exec_schema_version" in block and block.get("verification") == "probes":
            out.append(os.path.basename(path)[:-len(".yml")])
    return out


def sandbox_setting(adapter, primary, read_json):
    """The first settings file that turns the sandbox on, or None (OQ-4)."""
    spec = adapter.block.get("sandbox_refuse")
    if not spec:
        return None
    for path in spec.get("files", []):
        if path.startswith("$HOME"):
            full = ha.expand_user_path(path)
        else:
            full = os.path.join(primary, path)
        doc = read_json(full)
        for key in spec.get("key", []):
            doc = doc.get(key) if isinstance(doc, dict) else None
        if doc is True:
            return full
    return None
