#!/usr/bin/env python3
"""agents_render — render the ``model:`` frontmatter of ``agents/*.md`` from tiers.

REQ-516. Each agent declares a stable ``tier:`` class; a config section maps
class -> model alias (with optional per-agent overrides); this module resolves
each agent's model by precedence and atomically stamps the ``model:`` line into
the file. With no config, the shipped per-agent defaults reproduce today's exact
assignments (BR-3) — zero behavior change.

Pure standard library on purpose (REQ-519 ADR-1): ``adlc agents render`` must run
on a machine that never opted into the delegation venv, so it cannot import the
delegation package or any third-party dependency. The flat config reader mirrors
``tools/delegate/_common.py:parse_delegate_config`` (REQ-515 ADR-3) rather than
pulling in PyYAML.

The render and the drift check (``check_drift``) share one resolution + parse
code path so the drift report can never diverge from what render would write
(BR-5, LESSON-006 carve-out).
"""

import argparse
import os
import re
import sys

# --- shipped defaults: agent-name -> (tier, model) --------------------------
# Captured from the committed ``agents/*.md`` at REQ-516 implementation time
# (18 agents on origin/main @ REQ-519). This per-agent map IS the zero-config
# authority (ADR-1): the ``reviewer`` class spans both opus and sonnet today, so
# a class->one-model collapse would change behavior and violate BR-3. The class
# map exists only as the adopter's override lever; with no config every agent
# resolves to its individually-shipped value below. Agents added after REQ-516
# take an existing agent's tier and model: ``lite-reviewer`` (REQ-652 ADR-7)
# and ``arbiter`` (REQ-723) match ``correctness-reviewer``. REQ-741 adds two:
# ``tester`` takes ``task-implementer``'s tier and model, and ``comparator``
# takes ``correctness-reviewer``'s. REQ-749's ``sizer`` takes ``comparator``'s.
_SHIPPED_DEFAULTS = {
    "adversary": ("reviewer", "opus"),
    "arbiter": ("reviewer", "opus"),
    "comparator": ("reviewer", "opus"),
    "correctness-reviewer": ("reviewer", "opus"),
    "lite-reviewer": ("reviewer", "opus"),
    "reflector": ("reviewer", "opus"),
    "security-auditor": ("reviewer", "opus"),
    "sizer": ("reviewer", "opus"),
    "architecture-reviewer": ("reviewer", "sonnet"),
    "quality-reviewer": ("reviewer", "sonnet"),
    "code-quality-auditor": ("reviewer", "sonnet"),
    "test-auditor": ("reviewer", "sonnet"),
    "api-cost-scanner": ("scanner", "sonnet"),
    "db-perf-scanner": ("scanner", "sonnet"),
    "latency-scanner": ("scanner", "sonnet"),
    "architecture-mapper": ("explorer", "haiku"),
    "convention-auditor": ("explorer", "haiku"),
    "cross-family-reviewer": ("explorer", "haiku"),
    "delegate-pre-pass": ("explorer", "haiku"),
    "feature-tracer": ("explorer", "haiku"),
    "integration-explorer": ("explorer", "haiku"),
    "task-implementer": ("implementer", "opus"),
    "tester": ("implementer", "opus"),
    "pipeline-runner": ("orchestrator", "opus"),
}

_CLASSES = ("reviewer", "scanner", "explorer", "implementer", "orchestrator")
_ALIASES = ("opus", "sonnet", "haiku", "inherit")

# Full-model-id escape hatch (BR-7): a lowercase token containing both a digit
# AND a hyphen, e.g. ``claude-opus-4-8``. Conservative on purpose; anything that
# is not an alias and not this shape fails loud. The digit requirement (enforced
# in ``_value_ok``, not the regex) is what makes a typo'd alias like
# ``claude-opus`` or ``sonet-fast`` fail loud instead of silently passing
# through as a "model id".
_FULL_ID_RE = re.compile(r"^[a-z][a-z0-9.]*(-[a-z0-9.]+)+$")
_HAS_DIGIT_RE = re.compile(r"[0-9]")

# Header comment marking model: as derived (BR-1). Kept in sync with TASK-001.
_HEADER_COMMENT = (
    "<!-- model: is rendered by `adlc agents render` from tier: + "
    "~/.claude/adlc/config.yml; do not hand-edit. -->"  # adlc-home: default
)


class ConfigError(Exception):
    """Raised on an invalid config value (BR-7). Carries a fail-loud message."""


# --------------------------------------------------------------------------
# Config reading (flat, no PyYAML — mirrors _common.parse_delegate_config)
# --------------------------------------------------------------------------
def _config_path(path=None):
    """``path``, else the machine config: ``$ADLC_CONFIG``, else
    ``<ADLC_HOME>/adlc/config.yml`` (REQ-654). An unusable ``ADLC_HOME`` is a
    :class:`ConfigError` naming the variable, never a read of the default."""
    if path:
        return path
    override = os.environ.get("ADLC_CONFIG")
    if override:
        # A set ADLC_CONFIG never consults the home (REQ-654 BR-2), so it needs
        # no resolver: this module is also loaded alone, by lint-skills' drift
        # check, from a tree that may carry nothing else.
        return override
    import adlc_home  # sibling, pure stdlib
    try:
        return adlc_home.machine_config_path()
    except adlc_home.AdlcHomeError as exc:
        raise ConfigError(str(exc))


def _strip_inline(value):
    """Strip surrounding quotes and a trailing ``# comment`` from a YAML scalar."""
    value = value.strip()
    if value[:1] not in ("'", '"'):
        hashpos = value.find(" #")
        if hashpos != -1:
            value = value[:hashpos].strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return value


def parse_agents_config(path=None):
    """Parse the ``agents:`` block (``classes:`` / ``overrides:`` sub-maps).

    Minimal two-level flat reader. Returns
    ``{"classes": {...}, "overrides": {...}}`` with only the keys present; an
    absent file or ``agents:`` section yields ``{"classes": {}, "overrides": {}}``
    (the shipped-defaults configuration, BR-3). Ignores every other top-level
    section (including REQ-515's sibling ``delegate:`` block) so both coexist.
    """
    out = {"classes": {}, "overrides": {}}
    try:
        with open(_config_path(path), "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return out

    in_agents = False
    agents_indent = 0
    cur_sub = None          # "classes" | "overrides" | None
    sub_indent = None       # indent of keys under the current sub-map
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        if not in_agents:
            if stripped == "agents:" and indent == 0:
                in_agents = True
                agents_indent = indent
            continue
        # Inside agents:. A return to top-level indent ends the block.
        if indent <= agents_indent:
            break
        # A sub-map header: "classes:" / "overrides:" with empty value.
        key_part = stripped.split(":", 1)[0].strip()
        value_part = stripped.split(":", 1)[1].strip() if ":" in stripped else ""
        if value_part == "" and key_part in ("classes", "overrides"):
            cur_sub = key_part
            sub_indent = None
            continue
        if cur_sub is None or ":" not in stripped:
            continue
        if sub_indent is None:
            sub_indent = indent
        if indent < sub_indent:
            # dedented out of the sub-map; could be the other sub-map header,
            # but that was handled above — here it means an unexpected key.
            cur_sub = None
            continue
        k, _, v = stripped.partition(":")
        out[cur_sub][k.strip()] = _strip_inline(v)
    _parse_harness_columns(lines, out)
    return out


#: The sub-keys `agents:` may hold (REQ-657 BR-5). Anything else is refused, never
#: silently ignored.
_AGENTS_SUBKEYS = ("classes", "overrides", "harness")


def _parse_harness_columns(lines, out):
    """Add ``out["harness"]`` (REQ-657 BR-5) when the ``agents:`` block has one.

    The block is re-read with the adapter framework's closed YAML subset, so an
    unknown sub-key under ``agents:`` (or under ``agents.harness.<name>``) is an
    error naming the key, carried in ``out["_error"]`` and raised by
    :func:`validate_config`. A config without a ``harness:`` block is returned
    unchanged, so every agent resolves exactly as before.
    """
    block = []
    inside = False
    for raw in lines:
        stripped = raw.strip()
        if not inside:
            if stripped == "agents:" and not raw[:1].isspace():
                inside = True
                block.append("agents:")
            continue
        if stripped and not stripped.startswith("#") and not raw[:1].isspace():
            break
        block.append(raw)
    if not inside:
        return
    import harness_yaml  # sibling, pure stdlib
    try:
        parsed = harness_yaml.loads("\n".join(block), "agents:")
    except harness_yaml.YamlError as exc:
        out["_error"] = "the agents: block is outside the supported syntax: %s" % exc
        return
    agents = parsed.get("agents") if isinstance(parsed, dict) else None
    if not isinstance(agents, dict):
        return
    for key in agents:
        if key not in _AGENTS_SUBKEYS:
            out["_error"] = ("agents.%s: unknown sub-key (allowed: classes, overrides, "
                             "harness.<name>.classes, harness.<name>.overrides)" % key)
            return
    if "harness" not in agents:
        return
    columns = {}
    harnesses = agents["harness"]
    if not isinstance(harnesses, dict):
        out["_error"] = "agents.harness: must map a harness name to classes/overrides"
        return
    for name, col in harnesses.items():
        if not isinstance(col, dict):
            out["_error"] = "agents.harness.%s: must hold classes: and/or overrides:" % name
            return
        entry = {"classes": {}, "overrides": {}}
        for sub, values in col.items():
            if sub not in ("classes", "overrides"):
                out["_error"] = ("agents.harness.%s.%s: unknown sub-key (allowed: classes, "
                                 "overrides)" % (name, sub))
                return
            if not isinstance(values, dict):
                out["_error"] = "agents.harness.%s.%s: must be a mapping" % (name, sub)
                return
            entry[sub] = {k: str(v) for k, v in values.items()}
        columns[name] = entry
    out["harness"] = columns


# --------------------------------------------------------------------------
# Validation (BR-7 — fail loud, no silent fall-through)
# --------------------------------------------------------------------------
def _value_ok(value):
    if value in _ALIASES:
        return True
    # Full-model-id escape hatch: must look like an id (hyphenated) AND carry a
    # version digit — so a bare typo'd alias (claude-opus, sonet-fast) fails loud.
    return bool(_FULL_ID_RE.match(value)) and bool(_HAS_DIGIT_RE.search(value))


def validate_config(config):
    """Raise ConfigError on the first invalid value, naming key/value/allowed set.

    Validates every value under ``classes`` and ``overrides`` BEFORE any file is
    written, so an invalid config never half-renders. Also rejects an unknown
    tier-class key under ``classes`` (a typo'd class would otherwise be silently
    ignored — also a fail-loud condition).
    """
    allowed = ", ".join(_ALIASES) + " (or a full model id like claude-opus-4-8)"
    if config.get("_error"):
        raise ConfigError(config["_error"])
    for name, col in config.get("harness", {}).items():
        for cls, value in col.get("classes", {}).items():
            if cls not in _CLASSES:
                raise ConfigError(
                    f"agents.harness.{name}.classes: unknown tier class '{cls}'. "
                    f"Allowed classes: {', '.join(_CLASSES)}."
                )
            if not _value_ok(value):
                raise ConfigError(
                    f"agents.harness.{name}.classes.{cls}: invalid model alias '{value}'. "
                    f"Allowed: {allowed}."
                )
        for agent, value in col.get("overrides", {}).items():
            if not _value_ok(value):
                raise ConfigError(
                    f"agents.harness.{name}.overrides.{agent}: invalid model alias "
                    f"'{value}'. Allowed: {allowed}."
                )
    for cls, value in config.get("classes", {}).items():
        if cls not in _CLASSES:
            raise ConfigError(
                f"agents.classes: unknown tier class '{cls}'. "
                f"Allowed classes: {', '.join(_CLASSES)}."
            )
        if not _value_ok(value):
            raise ConfigError(
                f"agents.classes.{cls}: invalid model alias '{value}'. "
                f"Allowed: {allowed}."
            )
    for agent, value in config.get("overrides", {}).items():
        if not _value_ok(value):
            raise ConfigError(
                f"agents.overrides.{agent}: invalid model alias '{value}'. "
                f"Allowed: {allowed}."
            )


# --------------------------------------------------------------------------
# Resolution (BR-2 precedence: override > class > shipped default)
# --------------------------------------------------------------------------
def resolve_model(agent, config, harness=None):
    """Resolve ``agent``'s model: override > class mapping > shipped default.

    With ``harness`` (REQ-657 BR-5) its column comes first: H's override > H's
    class > default override > default class > shipped default. A harness with no
    column resolves exactly as the default.
    """
    column = config.get("harness", {}).get(harness) if harness else None
    if column:
        if agent in column.get("overrides", {}):
            return column["overrides"][agent]
        tier = _SHIPPED_DEFAULTS[agent][0]
        if tier in column.get("classes", {}):
            return column["classes"][tier]
    overrides = config.get("overrides", {})
    if agent in overrides:
        return overrides[agent]
    tier, shipped = _SHIPPED_DEFAULTS[agent]
    classes = config.get("classes", {})
    if tier in classes:
        return classes[tier]
    return shipped


# --------------------------------------------------------------------------
# Frontmatter parsing + per-file rewrite (BR-4 — atomic, idempotent, surgical)
# --------------------------------------------------------------------------
def _split_frontmatter(text):
    """Return (pre, fm_lines, post_idx) where fm_lines is the frontmatter body.

    ``text`` is the whole file. ``fm_lines`` is the list of lines BETWEEN the
    opening and closing ``---`` fences (exclusive). Returns ``None`` if there is
    no well-formed frontmatter block.
    """
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return (lines, 1, i)  # open at 0, close at i
    return None


def _render_text(text, model):
    """Return the file text with the frontmatter ``model:`` line set to ``model``.

    ``model == "inherit"`` removes the line entirely. Only the ``model:`` line is
    touched; every other line is byte-preserved. If no change is needed the input
    is returned unchanged (caller skips the write — idempotence).
    """
    split = _split_frontmatter(text)
    if split is None:
        return text  # no frontmatter — leave untouched (defensive)
    lines, open_idx, close_idx = split
    fm = lines[open_idx:close_idx]

    model_pos = None
    tier_pos = None
    for j, line in enumerate(fm):
        if line.startswith("model:") and model_pos is None:
            model_pos = j
        if line.startswith("tier:") and tier_pos is None:
            tier_pos = j

    if model == "inherit":
        if model_pos is not None:
            del fm[model_pos]
        # else already absent — no-op
    else:
        new_line = f"model: {model}"
        if model_pos is not None:
            fm[model_pos] = new_line
        else:
            # Re-add after tier: (deterministic position); else at the top.
            insert_at = (tier_pos + 1) if tier_pos is not None else 0
            fm.insert(insert_at, new_line)

    new_lines = lines[:open_idx] + fm + lines[close_idx:]
    return "\n".join(new_lines)


def _atomic_write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _agents_dir(root):
    return os.path.join(root, "agents")


def _iter_agents(root):
    """Yield (agent_name, path) for every known agent file present under root."""
    adir = _agents_dir(root)
    for name in sorted(_SHIPPED_DEFAULTS):
        path = os.path.join(adir, name + ".md")
        if os.path.isfile(path):
            yield name, path


def _current_model(text):
    """The agent's on-disk model alias, or ``"inherit"`` if the line is absent."""
    split = _split_frontmatter(text)
    if split is None:
        return None
    lines, open_idx, close_idx = split
    for line in lines[open_idx:close_idx]:
        if line.startswith("model:"):
            return line.split(":", 1)[1].strip()
    return "inherit"


def render(root, config, write=True):
    """Render every agent's ``model:`` from ``config``. Returns a report list.

    Each report entry is ``(agent, old_model, new_model, changed)``. With
    ``write=False`` no file is touched (used by ``--check`` / ``check_drift``).
    Validation runs first (BR-7) so an invalid config never half-renders.
    """
    validate_config(config)
    report = []
    for name, path in _iter_agents(root):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        old = _current_model(text)
        target = resolve_model(name, config)
        new_text = _render_text(text, target)
        changed = new_text != text
        if changed and write:
            _atomic_write(path, new_text)
        report.append((name, old, target, changed))
    return report


def check_drift(root, config=None):
    """Return the list of (agent, expected, actual) where on-disk != resolved.

    Read-only. Shares ``render``'s resolution + parse path so it can never
    diverge from what ``render`` would write (BR-5).
    """
    if config is None:
        config = parse_agents_config()
    validate_config(config)
    drift = []
    for name, path in _iter_agents(root):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        actual = _current_model(text)
        expected = resolve_model(name, config)
        if actual != expected:
            drift.append((name, expected, actual))
    return drift


# --------------------------------------------------------------------------
# Copy renders for other harnesses (REQ-657 BR-4, ADR-9)
# --------------------------------------------------------------------------
def harness_model(adapter, resolved, notices):
    """The model id a copy carries, or ``None`` to omit ``model:`` (BR-5)."""
    if resolved == "inherit":
        return None
    if resolved in _ALIASES:
        mapped = adapter["tier_map"].get(resolved, "unverified")
        if mapped == "unverified":
            notice = (f"{adapter['name']}: tier_map {resolved} is unverified — model: omitted "
                      f"for agents that resolve to it")
            if notice not in notices:
                notices.append(notice)
            return None
        return mapped
    return resolved  # a full model id from the escape hatch, written as-is


def _copy_dir(adapter):
    import harness_adapter
    spec = adapter["paths"]["agents"]
    return harness_adapter.expand_user_path(spec["user"])


def plan_copies(adapter, root, config):
    """``[(agent, path, text)]`` for every canonical agent, plus stderr notices."""
    import harness_adapter
    import harness_render
    validate_config(config)
    notices = []
    out = []
    dest = _copy_dir(adapter)
    fmt = harness_adapter.FORMATS.get(adapter["formats"].get("agents"), {})
    suffix = fmt.get("agent_suffix", ".md")
    for name, path in _iter_agents(root):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        model = harness_model(adapter, resolve_model(name, config, adapter["name"]), notices)
        rendered = harness_render.render_agent_copy(adapter, name, text, model, notices)
        out.append((name, os.path.join(dest, name + suffix), rendered))
    return out, notices


def _refuse_foreign_copies(adapter, plans):
    """Where the user keeps agents too, a target without the marker is theirs: refuse
    before the first write, so a render never stops half done (REQ-658 ADR-6)."""
    import harness_adapter
    import harness_render
    if not harness_adapter.FORMATS.get(adapter["formats"].get("agents"), {}).get("agent_header"):
        return
    foreign = []
    for _name, path, _text in plans:
        try:
            with open(path, encoding="utf-8") as fh:
                if harness_render.AGENT_MARKER not in fh.read():
                    foreign.append(path)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):  # unreadable, or not text: not this toolkit's file
            foreign.append(path)
    if foreign:
        raise ConfigError("refusing to overwrite %s: not rendered by this toolkit. Move it "
                          "away, then render again; nothing was written" % ", ".join(foreign))


def render_copies(adapter, root, config, write=True):
    """Write the copies atomically; ``[(agent, path, changed)]``. Idempotent."""
    plans, notices = plan_copies(adapter, root, config)
    for notice in notices:
        sys.stderr.write(notice + "\n")
    _refuse_foreign_copies(adapter, plans)
    report = []
    for name, path, text in plans:
        try:
            with open(path, encoding="utf-8") as fh:
                current = fh.read()
        except FileNotFoundError:
            current = None
        changed = current != text
        if changed and write:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            _atomic_write(path, text)
        report.append((name, path, changed))
    return report


def check_copy_drift(adapter, root, config=None):
    """``[(agent, why)]`` where a copy differs from a fresh render. Read-only."""
    if config is None:
        config = parse_agents_config()
    plans, _notices = plan_copies(adapter, root, config)
    drift = []
    for name, path, text in plans:
        try:
            with open(path, encoding="utf-8") as fh:
                current = fh.read()
        except FileNotFoundError:
            drift.append((name, "missing"))
            continue
        if current != text:
            drift.append((name, "differs"))
    return drift


# --------------------------------------------------------------------------
# CLI entry — `adlc agents render [--check] [--config PATH] [--root PATH]
#                                 [--harness NAME] [--adapter-path FILE]`
# --------------------------------------------------------------------------
def _repo_root():
    """Toolkit checkout root, resolving through the skills symlink via git."""
    here = os.path.dirname(os.path.abspath(__file__))
    import subprocess
    try:
        out = subprocess.run(
            ["git", "-C", here, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        if out:
            return out
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return os.path.dirname(os.path.dirname(here))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="adlc agents", description=__doc__)
    sub = parser.add_subparsers(dest="action")
    p_render = sub.add_parser("render", help="stamp model: into agents/*.md from tiers")
    p_render.add_argument("--check", action="store_true",
                          help="report drift only; write nothing (non-zero exit on drift)")
    p_render.add_argument("--config", default=None, help="path to config.yml")
    p_render.add_argument("--root", default=None, help="toolkit checkout root")
    p_render.add_argument("--harness", default=None,
                          help="render for this harness's adapter (default: the in-place "
                               "stamp Claude Code's agents mount serves)")
    p_render.add_argument("--adapter-path", default=None,
                          help="load a test-only adapter from this file (REQ-657 BR-1)")

    ns = parser.parse_args(argv)
    if ns.action != "render":
        parser.print_help()
        return 2

    root = ns.root or _repo_root()
    if ns.harness or ns.adapter_path:
        import harness_adapter
        try:
            adapter = harness_adapter.resolve_adapter(ns.harness, ns.adapter_path)
        except harness_adapter.AdapterError as exc:
            sys.stderr.write(f"adlc agents render: {exc}\n")
            return 2
        spec = adapter["paths"].get("agents", {})
        mode = spec.get("mode", "unsupported")
        if mode == "rendered" and "user" in spec:
            try:
                config = parse_agents_config(ns.config)
                if ns.check:
                    drift = check_copy_drift(adapter, root, config)
                    if drift:
                        sys.stderr.write(f"agent copy drift for {adapter['name']}:\n")
                        for name, why in drift:
                            sys.stderr.write(f"  {name}: {why}\n")
                        return 1
                    print(f"no agent copy drift for {adapter['name']}")
                    return 0
                report = render_copies(adapter, root, config, write=True)
            except ConfigError as exc:
                sys.stderr.write(f"adlc agents render: {exc}\n")
                return 2
            changed = [r for r in report if r[2]]
            for name, path, _c in changed:
                print(f"  {name}: {path}")
            print(f"rendered {len(report)} agents for {adapter['name']}, {len(changed)} changed")
            return 0
        if mode.startswith("via:"):
            # The other harness's path is data, read from its adapter (REQ-656 BR-9).
            try:
                via = harness_adapter.resolve_adapter(mode[len("via:"):])
            except harness_adapter.AdapterError as exc:
                sys.stderr.write(f"adlc agents render: {exc}\n")
                return 2
            where = via["paths"].get("agents", {}).get("user", mode)
            where = where.replace("$HOME", "~", 1)
            print(f"{adapter['name']} reads {where} directly ({mode}) — nothing to render")
            return 0
        if mode != "mounted":
            print(f"{adapter['name']}: agents surface is {mode} — nothing to render")
            return 0
        # mounted: the mount serves the canonical files, so this is the in-place
        # stamp below, byte for byte (ADR-9).
    try:
        config = parse_agents_config(ns.config)
        if ns.check:
            drift = check_drift(root, config)
            if drift:
                sys.stderr.write("agent model drift (expected != actual):\n")
                for name, expected, actual in drift:
                    sys.stderr.write(f"  {name}: expected {expected}, found {actual}\n")
                return 1
            print("no agent model drift")
            return 0
        report = render(root, config, write=True)
    except ConfigError as exc:
        sys.stderr.write(f"adlc agents render: {exc}\n")
        return 2

    changed = [r for r in report if r[3]]
    for name, old, new, _ in changed:
        print(f"  {name}: {old} -> {new}")
    print(f"rendered {len(report)} agents, {len(changed)} changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
