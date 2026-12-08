#!/usr/bin/env python3
"""harness_cli — ``adlc harness install | render | doctor | drift | check-name`` (REQ-657 BR-2).

Data-driven verbs over the adapter framework. The project root is the caller's
(``git rev-parse --show-toplevel`` from the cwd, else the cwd); toolkit assets —
adapters, ``templates/``, goldens — come from the script's own root, never one for
the other (LESSON-397).

* ``render``   writes any surface of any adapter at a scope (default ``project``),
  atomically and idempotently; ``--dry-run`` writes nothing; ``--check`` is the
  toolkit's parity check (goldens + in-tree renders, BR-13) and is read-only;
  ``--write-goldens`` rewrites the goldens; ``--scope exec`` prints the structured
  exec entries and writes nothing; ``--scope user`` writes a copy harness's agents.
* ``install``  writes a harness's user-level surfaces only (BR-3); ``--all``
  iterates the harnesses ``adlc harness detect`` reports present,
  ``--only-if-detected`` writes nothing without the binary, and ``--writable-root``
  unions one path into a user config's owned array (REQ-655). ``--exec`` writes the
  harness's exec user policy file instead, whole and atomically (REQ-662 BR-4).
* ``doctor``   runs ``harness:<name>`` and ``render-currency:<name>`` (BR-15), and for an
  installed harness with an exec block prints ``exec: verified`` or ``exec: unverified
  (<ids>)``, recomputed (REQ-662 BR-14).
* ``drift``    classifies the project's rendered files with template posture for
  ``/template-drift`` (ADR-11); read-only. ``--opted-in`` adds each shipped adapter
  the project has the main file of.
* ``family``   prints the model family of the harness this process runs under, one
  ``ModelFamily`` value, and exits 0 (REQ-722 ADR-2); read-only.
* ``check-name`` exits 0 when every name it is given ships an adapter, else prints the
  first bad name's refusal and exits 2, so `/init` can check its whole list before it
  writes (REQ-739 ADR-3); read-only.

A retired harness name (``harness.RETIRED``) is refused by every verb before it reads,
resolves or writes anything, with the entry's text and exit 2 (REQ-739 ADR-2).

``--adapter-path <file>`` is the only way a non-detect adapter loads; ``install
--all`` refuses it. Pure standard library.
"""

import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import harness_adapter as ha  # noqa: E402
import harness_render as hr  # noqa: E402

VERBS = ("install", "render", "doctor", "drift", "family", "check-name")

#: The exec engine sets this to the run's REQ id in every child it launches (REQ-662 ADR-9).
EXEC_RUN_ENV = "ADLC_EXEC_RUN"
#: Claude Code sets this to ``1`` in the shells it starts: observed in a Claude Code 2.1.330
#: desktop shell on 2026-11-24 (REQ-722 TASK-279). ``checks.py``'s note that it is unverified
#: predates that observation.
CLAUDE_CODE_ENV = "CLAUDECODE"
#: The adapter ``CLAUDE_CODE_ENV`` names.
CLAUDE_CODE_HARNESS = "claude"
#: Claude Code's second marker, set beside ``CLAUDECODE`` in the same shells (observed with it,
#: 2026-11-24). Arm 2 needs both, so a lone inherited ``CLAUDECODE`` is not enough.
CLAUDE_CODE_ENTRY_ENV = "CLAUDE_CODE_ENTRYPOINT"
#: Variables another harness sets for the commands it runs. A shell started by Claude Code
#: passes its markers on to whatever it launches, so a Codex session started from one carries
#: ``CLAUDECODE=1`` too; Codex sets these in its sandboxed children. Only exact names count:
#: a configuration or terminal variable (``CODEX_HOME``, ``TERM_PROGRAM``) says nothing
#: about which harness runs this process. A harness that sets no child marker of its own is a
#: recorded residual.
OTHER_HARNESS_ENV = ("CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED")


def project_root():
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=10, stdin=subprocess.DEVNULL)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return os.getcwd()


def _report_findings(adapter, findings, remedies, err, summary=True):
    shown = [f for f in findings if f.verdict != "exact"]
    for f in shown:
        err.write("fidelity: %s\n" % f.format())
    for line in hr.fidelity_summary(adapter, findings) if summary else ():
        err.write("fidelity: %s\n" % line)
    for remedy in dict.fromkeys(remedies):
        err.write("remedy: %s\n" % remedy)


def _agent_copies(adapter, toolkit, args, out, err):
    """``--scope user`` writes a copy harness's agents; a project render never does,
    so `/init` writes nothing under the home directory (REQ-656 ADR-9). The number
    written, or ``None`` on a bad tier config."""
    spec = adapter["paths"].get("agents", {})
    if spec.get("mode") != "rendered" or "user" not in spec:
        return 0
    if args.scope != "user":
        out.write("agents: user-level copies are not part of a project render; run `adlc "
                  "harness install --harness %s`\n" % adapter["name"])
        return 0
    import agents_render
    try:
        report = agents_render.render_copies(adapter, toolkit, agents_render.parse_agents_config(),
                                             write=not args.dry_run)
    except agents_render.ConfigError as exc:
        err.write("adlc harness render: %s\n" % exc)
        return None
    changed = sum(1 for r in report if r[2])
    out.write("  agents     %s %d copies under %s, %d changed\n"
              % (adapter["name"], len(report), spec["user"], changed))
    return 0 if args.dry_run else changed


def _copy_currency(args, toolkit, out):
    """A harness's rendered agent copies against a fresh render, once any were written:
    `render-currency`'s comparison, so a hand edit fails `--check` too (REQ-655 BR-2)."""
    import agents_render
    adapter = ha.resolve_adapter(args.harness, args.adapter_path, toolkit)
    spec = adapter["paths"].get("agents", {})
    if spec.get("mode") != "rendered" or "user" not in spec or \
            not os.path.isdir(ha.expand_user_path(spec["user"])):
        return 0
    try:
        drift = agents_render.check_copy_drift(adapter, toolkit)
    except agents_render.ConfigError as exc:
        out.write("invalid tier config: %s\n" % exc)
        return 1
    for name, why in drift:
        out.write("%-14s %-8s %-22s %s\n" % ("drifted", adapter["name"], "agents",
                                              "%s/%s (%s)" % (spec["user"], name, why)))
    return len(drift)


def _writable_root_remedy(adapter, result, root, out):
    """BR-10: print the stanza `/init` must not write, when the gate says it is needed."""
    if "user_owned" not in adapter["paths"].get("config", {}) or \
            not hr.writable_roots_needed(result):
        return
    try:
        common = subprocess.run(["git", "-C", root, "rev-parse", "--git-common-dir"],
                                capture_output=True, text=True, timeout=10,
                                stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        common = ""
    if not common:
        return
    path = os.path.abspath(os.path.join(root, common))
    out.write("remedy: a linked worktree cannot commit here until your user config holds this "
              "(`adlc harness install --harness %s --writable-root %s` writes it):\n%s"
              % (adapter["name"], path, hr.writable_root_stanza(adapter, path)))


def _streams(out, err):
    """``out`` and ``err``, each ``sys.stdout`` or ``sys.stderr`` as it is now when not given:
    read at the call, never bound at import, so a caller that redirects the streams after
    this module was first imported (a test's ``capsys``) reads what the command wrote."""
    return (sys.stdout if out is None else out), (sys.stderr if err is None else err)


def _refuse_retired(name, err):
    """2, with the retirement text on ``err``, when ``name`` is a retired harness; else 0.

    Each verb calls it first, before a path is built from the name or anything is read or
    written (REQ-739 ADR-2). The text is ``harness.retired_message``'s, printed as it is,
    so every verb prints the same bytes. ``resolve_adapter`` raises ``HarnessRetired`` with
    the same text for any caller that does not come through here.
    """
    import harness
    message = harness.retired_message(name)
    if message is None:
        return 0
    err.write(message + "\n")
    return 2


def cmd_render(args, out=None, err=None):
    out, err = _streams(out, err)
    if _refuse_retired(args.harness, err):
        return 2
    toolkit = ha.toolkit_dir()
    if args.check or args.write_goldens:
        if args.adapter_path:
            paths = [args.adapter_path]
        elif args.harness:
            paths = [os.path.join(ha.adapters_dir(toolkit), args.harness + ".yml")]
        else:
            paths = None
        try:
            if args.write_goldens:
                written = hr.write_goldens(toolkit, paths)
                for rel in written:
                    out.write("  written    %s\n" % rel)
                out.write("goldens: %d written\n" % len(written))
                return 0
            results = hr.parity(toolkit, paths)
        except ha.AdapterError as exc:
            err.write("adlc harness render: %s\n" % exc)
            return 2
        bad = 0
        for harness, surface, path, status, diff in results:
            out.write("%-14s %-8s %-22s %s\n" % (status, harness, surface, path))
            if diff:
                out.write(diff if diff.endswith("\n") else diff + "\n")
            if status != "in-parity":
                bad += 1
        if args.harness or args.adapter_path:
            bad += _copy_currency(args, toolkit, out)
        out.write("parity: %d checked, %d not in parity\n" % (len(results), bad))
        return 1 if bad else 0
    if not args.harness:
        err.write("adlc harness render: --harness <name> is required (or --check)\n")
        return 2
    try:
        adapter = ha.resolve_adapter(args.harness, args.adapter_path, toolkit)
    except ha.AdapterError as exc:
        err.write("adlc harness render: %s\n" % exc)
        return 2
    root = project_root()
    result = hr.result_for(adapter, toolkit)
    surfaces = (args.surface,) if args.surface else None
    if args.scope == "exec":
        try:
            entries, findings = hr.exec_entries(adapter, toolkit, result)
        except hr.RenderError as exc:
            err.write("adlc harness render: %s\n" % exc)
            return 2
        out.write(hr.dumps_json({"harness": adapter["name"], "scope": "exec",
                                 "entries": entries}))
        _report_findings(adapter, findings, [], err, summary=False)
        return 0
    try:
        plans, printed = hr.plan_surfaces(adapter, args.scope, root, toolkit, surfaces, result)
    except (hr.RenderError, ha.AdapterError, ValueError) as exc:
        err.write("adlc harness render: %s\n" % exc)
        return 2
    head = "%s render of %s at %s scope (%s)\n" % (
        "dry-run" if args.dry_run else "", adapter["name"], args.scope,
        root if args.scope == "project" else "user home")
    out.write(head.lstrip())
    try:
        written, unchanged = hr.apply_plans(plans, dry_run=args.dry_run, force=args.force,
                                            out=out)
    except hr.RenderError as exc:
        err.write("adlc harness render: %s\n" % exc)
        return 2
    if not surfaces or "agents" in surfaces:
        copies = _agent_copies(adapter, toolkit, args, out, err)
        if copies is None:
            return 2
        written += copies
    for plan in plans:
        if plan.write_mode == "prepend-import" and not args.dry_run:
            current = hr.read_text(plan.path) or ""
            if current != plan.content:
                out.write("follow-up: %s kept every line it had (a %s import was added only if "
                          "absent). Move its harness-neutral lines into AGENTS.md by hand; keep "
                          "the Claude-specific ones below the import (BR-12).\n"
                          % (plan.rel, hr.IMPORT_LINE))
    for surface, fmt in printed:
        if surface == "permissions":
            body, findings, remedies = hr.printed_text(adapter, toolkit, result)
            out.write("printed %s (apply it yourself; nothing is written):\n%s" % (surface, body))
            _report_findings(adapter, findings, remedies, err)
    if (not surfaces or "permissions" in surfaces) and "permissions" in adapter["paths"]:
        spec = adapter["paths"]["permissions"]
        if spec["mode"] == "rendered" and args.scope in spec:
            perms = ha.load_permissions(ha.permissions_path(toolkit))
            _rules, findings, extras = hr.render_permissions(adapter, perms, args.scope, result)
            _report_findings(adapter, findings, extras["remedies"], err)
        elif args.scope == "user" and spec["mode"] == "rendered":
            perms = ha.load_permissions(ha.permissions_path(toolkit))
            rules, findings, extras = hr.render_permissions(adapter, perms, "user", result)
            out.write("%s declares no user-scope permissions path (its allowlist travels in the "
                      "project layer): nothing written. The user-scope render would carry %d "
                      "rule(s), routine none:\n" % (adapter["name"], len(rules)))
            fmt = adapter["formats"].get("permissions", "rules-json")
            out.write(hr.FORMATS[fmt](rules, extras, None))
            _report_findings(adapter, findings, [], err, summary=False)
    if args.scope == "project":
        _writable_root_remedy(adapter, result, root, out)
    if args.dry_run:
        out.write("dry-run: nothing written\n")
    elif written == 0:
        out.write("zero actions: nothing written (%d unchanged or kept)\n" % unchanged)
    else:
        out.write("%d written, %d unchanged\n" % (written, unchanged))
    return 0


def _install_one(adapter, toolkit, dry_run, out):
    """Write ``adapter``'s user-level surfaces; ``(written, notes)``."""
    import agents_render
    written = 0
    notes = []
    spec = adapter["paths"].get("agents")
    if spec and spec["mode"] == "rendered" and "user" in spec:
        config = agents_render.parse_agents_config()
        report = agents_render.render_copies(adapter, toolkit, config, write=not dry_run)
        written += sum(1 for r in report if r[2])
        notes.append("agents: %d copies under %s" % (len(report), spec["user"]))
    elif spec:
        notes.append("agents: %s (served by the mount, REQ-654; nothing to render)"
                     % spec["mode"])
    plans, printed = hr.plan_surfaces(adapter, "user", toolkit, toolkit,
                                      surfaces=("permissions", "hooks", "instructions",
                                                ha.SKILLS_SURFACE))
    if any(surface == "permissions" for surface, _fmt in printed):
        notes.append("permissions: printed, never written here; `adlc harness render "
                     "--harness %s --surface permissions` prints the rule set to apply "
                     "yourself" % adapter["name"])
    if plans:
        w, _u = hr.apply_plans(plans, dry_run=dry_run, force=False, out=out)
        written += w
    elif adapter["paths"].get("permissions", {}).get("user"):
        notes.append("delegation is not installed, so no user-level rules or routing block")
    else:
        notes.append("permissions and hooks: no user-level path (they travel in the project "
                     "layer)")
    return written, notes


def _install_exec(args, toolkit, out, err):
    """``install --exec --harness <name>``: the exec block's ``user_policy_file``, the deny
    tier the engine renders for it, written whole and atomically under the policy folder's lock
    and the folder recorded for the engine's launch checks (``exec_surfaces``, REQ-662 BR-4).
    A second run leaves the file as it is. An adapter that declares none has nothing to
    install."""
    import exec_adapter as ea
    import exec_surfaces as esf
    import exec_verify as ev
    if args.all or not args.harness or args.writable_root or args.only_if_detected:
        err.write("adlc harness install: --exec names one harness (--harness <name>) and takes "
                  "no --all, --writable-root or --only-if-detected\n")
        return 2
    try:
        adapter = ea.load(args.harness, toolkit, args.adapter_path)
        files = adapter.rule_files("feat/install", (), ev.read_result(adapter, toolkit))
        path = esf.policy_path(adapter.adapter, os.environ)
    except (ea.ExecRefused, esf.SurfaceRefused) as exc:
        err.write("adlc harness install: %s\n" % exc)
        return 2
    text = files.user_policy_file if files is not None else None
    if path is None or text is None:
        out.write("%s: nothing to install — its exec block declares no user policy file\n"
                  % adapter.name)
        return 0
    if esf.found(os.path.dirname(path), os.path.basename(path)) == esf.sha256_text(text):
        verb = "unchanged"
    elif args.dry_run:
        out.write("%s: dry-run: would write %s\n" % (adapter.name, path))
        return 0
    else:
        verb = "written"
    if not args.dry_run:
        try:
            esf.install_policy_file(adapter.adapter, os.environ, text)
        except (esf.SurfaceRefused, OSError) as exc:
            err.write("adlc harness install: %s\n" % exc)
            return 2
    out.write("%s: %s %s — the exec deny tier, beside your own rules; every exec run "
              "checks this folder against what was recorded now\n" % (adapter.name, verb, path))
    return 0


def cmd_install(args, out=None, err=None):
    out, err = _streams(out, err)
    if _refuse_retired(args.harness, err):
        return 2
    import harness_doctor
    toolkit = ha.toolkit_dir()
    if getattr(args, "exec_policy", False):
        return _install_exec(args, toolkit, out, err)
    if args.all and args.adapter_path:
        err.write("adlc harness install: --all does not take --adapter-path\n")
        return 2
    if args.all and args.writable_root:
        err.write("adlc harness install: --writable-root names one harness\n")
        return 2
    names = []
    if args.all:
        import harness
        names = [p.name for p in harness.probe_all() if p.state == "present"]
    elif args.harness:
        names = [args.harness]
    else:
        err.write("adlc harness install: name a harness (--harness <name>) or --all\n")
        return 2
    # Every name is checked before the first one is written (REQ-739 ADR-2).
    for name in names:
        if _refuse_retired(name, err):
            return 2
    rc = 0
    for name in names:
        try:
            adapter = ha.resolve_adapter(name, None if args.all else args.adapter_path, toolkit)
        except ha.AdapterNotShipped:
            out.write("%s: no adapter ships for it yet — skipped\n" % name)
            continue
        except ha.AdapterError as exc:
            err.write("adlc harness install: %s\n" % exc)
            rc = 2
            continue
        if args.only_if_detected and not harness_doctor.binary_present(adapter):
            out.write("%s not detected on PATH: nothing written for it\n" % name)
            continue
        import agents_render
        try:
            written, notes = _install_one(adapter, toolkit, args.dry_run, out)
            if args.writable_root:
                written += hr.add_writable_root(adapter, args.writable_root, args.dry_run, out)
        except (hr.RenderError, agents_render.ConfigError, ValueError) as exc:
            err.write("adlc harness install: %s\n" % exc)
            rc = 2
            continue
        if written == 0:
            out.write("%s: nothing to write — %s\n" % (adapter["name"], "; ".join(notes)))
        else:
            out.write("%s: %d written — %s\n" % (adapter["name"], written, "; ".join(notes)))
    return rc


def cmd_doctor(args, out=None, err=None):
    out, err = _streams(out, err)
    if _refuse_retired(args.harness, err):
        return 2
    import harness_doctor
    toolkit = ha.toolkit_dir()
    if args.adapter_path:
        try:
            adapter = ha.load_adapter(args.adapter_path, toolkit=toolkit)
        except ha.AdapterError as exc:
            out.write("[FAIL] adapter — %s\n" % exc)
            return 1
        names = [adapter["name"]]
    elif args.harness:
        names = [args.harness]
    else:
        names = list(ha.detect_table())
    fails = 0
    profile = None
    for name in names:
        if not args.adapter_path:
            import checks
            import doctor
            profile = profile or doctor.build_profile()
            for o in doctor.run_checks(profile, checks.REGISTRY, ["harness:" + name]):
                out.write("[%s] %s — %s\n" % (o.result.value, o.id, o.detail))
        status, detail, remedy = harness_doctor.render_currency(name, args.adapter_path, toolkit)
        out.write("[%s] render-currency:%s — %s\n" % (status, name, detail))
        if status == "FAIL":
            fails += 1
            for line in remedy.splitlines():
                out.write("    -> fix: %s\n" % line)
        try:
            adapter = ha.resolve_adapter(name, args.adapter_path, toolkit)
        except ha.AdapterError:
            continue
        absent = None if status != "SKIP" else detail
        for row_id, rstatus, rdetail, rremedy in harness_doctor.row_outcomes(
                adapter, toolkit, skip_reason=absent):
            out.write("    [%s] row %s — %s\n" % (rstatus, row_id, rdetail))
            if rremedy:
                out.write("        -> fix: %s\n" % rremedy)
        # Report-only: the engine refuses an unverified launch; doctor says why.
        line = harness_doctor.exec_line(adapter, toolkit)
        if line:
            out.write("    %s\n" % line)
    return 1 if fails else 0


def _drift_adapters(args, root, toolkit):
    """The adapters to compare. ``--opted-in`` adds each shipped adapter the project
    already has a file of, so a harness nobody asked for is never reported ``missing``
    (REQ-656 BR-14)."""
    first = ha.resolve_adapter(args.harness or "claude", args.adapter_path, toolkit)
    return hr.opted_in_adapters(first, root, toolkit) if args.opted_in else [first]


def cmd_drift(args, out=None, err=None):
    out, err = _streams(out, err)
    if _refuse_retired(args.harness, err):
        return 2
    toolkit = ha.toolkit_dir()
    root = project_root()
    try:
        adapters = _drift_adapters(args, root, toolkit)
    except ha.AdapterError as exc:
        err.write("adlc harness drift: %s\n" % exc)
        return 2
    rows = []
    for adapter in adapters:
        rows.extend((adapter["name"], r, c, d) for r, c, d in hr.drift(adapter, root, toolkit))
    if args.json:
        out.write(hr.dumps_json([{"harness": n, "path": r, "classification": c, "details": d}
                                 for n, r, c, d in rows]))
    else:
        for name, rel, cls, details in rows:
            out.write("harness-config %s %s: %s\n" % (name, rel, cls))
            for d in details:
                out.write("  - %s\n" % d)
        if not rows:
            out.write("harness-config %s: no project-layer file to compare\n"
                      % adapters[0]["name"])
    return 1 if any(c in hr.DRIFT_FAILING for _n, _r, c, _d in rows) else 0


def exec_run_harness(environ, cwd):
    """The ``harness`` the exec engine recorded for the run ``ADLC_EXEC_RUN`` names, or None.

    Read from the engine's run record in its state directory, never from a working copy, so
    the session under review cannot write it (REQ-722 ADR-2). The run is the one whose digest
    ``ADLC_EXEC_RUN_TAG`` carries, which the engine sets beside ``ADLC_EXEC_RUN`` in every
    child; without a tag, the newest run of that REQ in the repo ``cwd`` belongs to, the
    lookup ``sprint-exec`` makes itself. A tag no run matches, a record of another REQ, and a
    record with no harness are each None: the caller reads ``unknown``, never another source.
    """
    import exec_ledger as el
    import sprint_exec as se
    req = environ.get(EXEC_RUN_ENV)
    tag = environ.get(se.RUN_TAG_ENV)
    if tag:
        hits = [path for path in el.run_dirs(environ) if se.run_tag(path) == tag]
        path = hits[0] if len(hits) == 1 else None
    else:
        try:
            path = el.find_run(se.repo_root(cwd), req, environ)
        except (se.Refused, OSError):
            path = None
    if not path:
        return None
    doc = el.read_json(os.path.join(path, el.RUN_RECORD), None)
    if not isinstance(doc, dict) or doc.get("req") != req:
        return None
    name = doc.get("harness")
    return name if isinstance(name, str) and name else None


def adapter_family(name, toolkit):
    """The family ``harness/<name>.yml`` in ``toolkit`` declares, or ``unknown``: a name with
    no shipped adapter, or one that does not load, establishes nothing (REQ-722 BR-3)."""
    try:
        return ha.model_family(ha.resolve_adapter(name, toolkit=toolkit))
    except ha.AdapterError:
        return ha.model_families().UNKNOWN


def implementer_family(environ, cwd, toolkit):
    """The ``ModelFamily`` of the model running this process (REQ-722 ADR-2), in fixed order:

    1. ``ADLC_EXEC_RUN`` set: the harness the exec run record names, through that adapter's
       ``model_family``. A set marker with no readable record is ``unknown``. It never falls
       through to the next arm, whose marker the session could set itself.
    2. ``CLAUDECODE=1`` with ``CLAUDE_CODE_ENTRYPOINT`` set, and no other harness's marker
       (``OTHER_HARNESS_ENV``): the ``claude`` adapter's ``model_family``. A marker is
       inherited by every process a Claude Code shell starts, so this arm is best effort; a
       session that sets these itself only mislabels its own review, and gains no
       transmission, which the delegation gate alone decides.
    3. Otherwise ``unknown``.

    The family is always the adapter's declaration, never the harness name. Adapters come
    from ``toolkit``, the installed toolkit, and never from the current directory's
    ``.adlc/`` (LESSON-718). The model's own claim about what it is never counts.
    """
    unknown = ha.model_families().UNKNOWN
    if environ.get(EXEC_RUN_ENV):
        name = exec_run_harness(environ, cwd)
        return adapter_family(name, toolkit) if name else unknown
    if (environ.get(CLAUDE_CODE_ENV) == "1" and environ.get(CLAUDE_CODE_ENTRY_ENV)
            and not any(environ.get(key) for key in OTHER_HARNESS_ENV)):
        return adapter_family(CLAUDE_CODE_HARNESS, toolkit)
    return unknown


def cmd_family(args, out=None, err=None):
    """Print one ``ModelFamily`` value and exit 0. Any failure reads ``unknown`` with one
    stderr line: a doubt about the family costs a skipped review, never a false claim."""
    out, err = _streams(out, err)
    try:
        family = implementer_family(os.environ, os.getcwd(), ha.toolkit_dir())
    except Exception as exc:  # noqa: BLE001 — every failure is `unknown` (ADR-2)
        err.write("adlc harness family: %s (%s); reading unknown\n"
                  % (exc.__class__.__name__, exc))
        family = "unknown"
    out.write(family + "\n")
    return 0


def cmd_check_name(args, out=None, err=None):
    """Exit 0 when every name ships an adapter. Otherwise print the first bad name's
    refusal, the retirement text or the loader's own error, and exit 2 (REQ-739 ADR-3).

    Read-only. `/init` renders one harness at a time, so it runs this over its whole
    ``--harness`` list first: a retired name later in the list must stop it before the
    first file is written. Each argument may be a comma-separated list, split here with
    empty entries skipped, so `/init` passes its value whole and no shell filter (whose
    ``[a-z]`` a locale can widen) decides which names are checked. The checks are the
    verbs' own (``_refuse_retired``, then ``resolve_adapter``), so the text is the one
    entry's.
    """
    out, err = _streams(out, err)
    toolkit = ha.toolkit_dir()
    for name in [n for arg in args.names for n in arg.split(",") if n]:
        if _refuse_retired(name, err):
            return 2
        try:
            ha.resolve_adapter(name, None, toolkit)
        except ha.AdapterError as exc:
            err.write("adlc harness check-name: %s\n" % exc)
            return 2
        except Exception as exc:  # noqa: BLE001 — a loader defect still stops /init's write
            # Not a bad name: say so, so the user is not sent to fix a list that is fine.
            err.write("adlc harness check-name: internal error while checking %r, not a "
                      "problem with the name: %s: %s\n" % (name, type(exc).__name__, exc))
            return 2
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="adlc harness", add_help=True)
    sub = parser.add_subparsers(dest="verb")
    r = sub.add_parser("render", help="render surfaces through an adapter (--check: parity)")
    r.add_argument("--harness")
    r.add_argument("--adapter-path", help="load a test-only adapter from this file")
    r.add_argument("--surface", choices=("agents", "permissions", "hooks", "instructions",
                                         "config", ha.SKILLS_SURFACE))
    r.add_argument("--scope", choices=("project", "user", "exec"), default="project")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--force", action="store_true", help="overwrite a create-mode file")
    r.add_argument("--check", action="store_true", help="parity only; write nothing")
    r.add_argument("--write-goldens", action="store_true",
                   help="rewrite harness/<name>/rendered/ from a fresh render")
    i = sub.add_parser("install", help="write a harness's user-level surfaces")
    i.add_argument("--harness")
    i.add_argument("--all", action="store_true")
    i.add_argument("--adapter-path")
    i.add_argument("--dry-run", action="store_true")
    i.add_argument("--only-if-detected", action="store_true",
                   help="write nothing when `adlc harness detect` does not find the binary")
    i.add_argument("--writable-root", metavar="PATH",
                   help="add this absolute path to the user config's owned array")
    i.add_argument("--exec", dest="exec_policy", action="store_true",
                   help="write the harness's exec user policy file (REQ-662 BR-4)")
    d = sub.add_parser("doctor", help="harness:<name> and render-currency:<name>")
    d.add_argument("--harness")
    d.add_argument("--adapter-path")
    t = sub.add_parser("drift", help="template-posture drift of the project layer")
    t.add_argument("--harness")
    t.add_argument("--adapter-path")
    t.add_argument("--opted-in", action="store_true",
                   help="also compare each shipped adapter the project has a file of")
    t.add_argument("--json", action="store_true")
    sub.add_parser("family", help="the implementer's model family for this process "
                                  "(REQ-722; one value, exit 0)")
    c = sub.add_parser("check-name", help="exit 0 when every name ships an adapter; else "
                                          "the first refusal and exit 2 (REQ-739)")
    c.add_argument("names", nargs="+", metavar="name",
                   help="a harness name or a comma-separated list; empty entries are skipped")
    return parser


def main(argv):
    args = build_parser().parse_args(argv)
    if args.verb == "family":
        # Reads no machine state under ADLC_HOME, and its contract is one value and exit 0.
        return cmd_family(args)
    if args.verb == "check-name":
        # Read-only, and reads nothing under ADLC_HOME: a bad ADLC_HOME must not hide
        # which name is wrong.
        return cmd_check_name(args)
    # A retired name is refused before ADLC_HOME is checked, so the retirement text is
    # what a broken ADLC_HOME and a retired name print together (REQ-739 BR-3).
    retired = _refuse_retired(getattr(args, "harness", None), sys.stderr)
    if retired:
        return retired
    import adlc_home
    problem = adlc_home.validate()
    if problem:
        sys.stderr.write("adlc harness: %s\n" % problem)
        return 2
    return {"render": cmd_render, "install": cmd_install, "doctor": cmd_doctor,
            "drift": cmd_drift, "family": cmd_family,
            "check-name": cmd_check_name}[args.verb](args)
