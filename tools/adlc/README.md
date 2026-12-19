# tools/adlc — the `adlc` umbrella CLI

`adlc` is the toolkit's user-facing command-line entry point. It is a
**pure-standard-library** Python CLI (no third-party deps, no venv) so it runs
on any machine that has the toolkit, cloned or installed as the Claude Code
plugin — including one that has never opted into delegation. Subcommands are
registered in a data-driven table (`SUBCOMMANDS` in `adlc.py`), so future REQs
add commands without touching dispatch logic.

How it reaches your PATH depends on the install route (REQ-669):

- **Plugin route.** The plugin's SessionStart hook appends `<plugin root>/scripts`
  to the PATH of the Claude Code session, after your own entries.
  [`scripts/adlc`](../../scripts/adlc) is a POSIX shim that runs
  `python3 <plugin root>/tools/adlc/adlc.py`. Outside a Claude Code session, run the
  shim by path; the hook records the plugin root in `~/.claude/adlc/plugin-root`:

  ```bash
  "$(cat ~/.claude/adlc/plugin-root)/scripts/adlc" doctor
  ```

- **Symlink route.** The root [`install.sh`](../../install.sh) writes a shim at
  `~/bin/adlc`.

On either route you can also run it directly from the toolkit root:

```bash
python3 tools/adlc/adlc.py doctor
adlc --version
```

## Subcommands

| Command | Purpose |
|---------|---------|
| `doctor` | Read-only environment health check (below). |
| `agents render` | Render `agents/*.md` `model:` frontmatter from tier classes + config (below). |
| `renumber` | Rename an artifact id repo-wide, collision-safe, dry-run by default (REQ-518). |
| `harness detect` | Read-only: which agent harnesses are installed, and whether each one's skills directory reaches this toolkit (REQ-654, below). |
| `harness probe` | The plan's §6 experiments against one installed harness, with one committed JSON result per harness (REQ-664, below). |
| `sprint-exec run \| resume \| status \| approve \| reject \| answer \| abort \| reissue` | The `/sprint` exec engine, a program that runs one headless harness per REQ and performs every one-way move itself (REQ-659, below). `approve` takes a one-time token as `--token`, and `answer` takes one on standard input (REQ-720); the supervisor prints both only on its dashboard. |
| `harness render \| install \| doctor \| drift` | The adapter framework: render any surface through `harness/<name>.yml`, write a harness's user-level surfaces, `render-currency:<name>`, and the project layer's template-posture drift (REQ-657, below). |
| `harness check-name <name>...` | Read-only: exit 0 when every name given ships an adapter (an argument may be a comma-separated list; empty entries are skipped), else print the first bad name's refusal and exit 2. `/init` runs it on every name of its `--harness` list before it writes anything (REQ-739, below). |
| `regression-check mode \| check` | Read-only: the project's `bugfix.regression_test` setting, and whether every resolved bug still has its regression test or a waiver (REQ-691, `regression_check.py` below). |
| `tests select \| diff \| gate` | The test baseline and targeted selection (REQ-743, `test_baseline.py` below): what a change's tests are, and which failures are new against the merge-base. `diff` and `gate` run tests; `gate` appends to `--state`. |
| `task-lint lint \| tier-check` | Read-only: the mechanical task checks `/architect` and `/validate` share, and Phase 4's per-tier Shared Contracts spelling check (REQ-746, `task_lint.py` below). Exit 0 pass, 1 a blocker or a variant, 2 could not run. |
| `phase start \| end \| task-start \| task-done \| carry \| terminal` | Every record due at a phase or task boundary of a `/proceed` run, in one call (REQ-748, `phase_cmd.py` below): the Gate Protocol check and update, `phaseHistory`, the `phase4` task writes, R1, R4, R5 and the lessons log-line, each through the writer its own fence called. |

Each is one entry in the data-driven `SUBCOMMANDS` table (REQ-519 BR-11).

## Machine state: `ADLC_HOME` (REQ-654)

Every machine-state path this CLI reads — the id counters and their locks, the
machine config, the delegate venv, the skills view — is under `ADLC_HOME`,
default `~/.claude`, resolved by [`adlc_home.py`](adlc_home.py). With it unset
every path is the one it always was. `ADLC_CONFIG` still names the config file
outright. A set `ADLC_HOME` that is empty or not absolute stops `adlc doctor`
before any check, with exit 2 and a message naming the variable.

The rule is `$ADLC_HOME`, else the pointer `~/.claude/.adlc-home`, else `~/.claude`
(REQ-663 BR-8). `install.sh --migrate-home` writes the pointer, so a session that
never sourced the rc file resolves a migrated home. A set `ADLC_HOME` that differs
from the pointer, and a pointer that is not a regular file, holds no absolute path,
or names a directory that does not exist, are errors at every resolver, never a
fall-through. Doctor reports those two states through `home-layout` alone, with exit 1,
because every other check reads the home that did not resolve. Its `profile:` line
names the home and what decided it.

The rule is written out three times — `adlc_home.py`,
[`partials/adlc-home.sh`](../../partials/adlc-home.sh) and
`tools/delegate/_machine_config.py::adlc_home` — because a partial cannot import
Python and the delegation tools import nothing from here;
[`tests/test_adlc_home.py`](tests/test_adlc_home.py) drives all three over one
input vector. Paths Claude Code owns (its config dir and plugin cache, the
`~/.claude/skills` and `~/.claude/agents` mounts) are not machine state and stay
where Claude Code reads them; the `adlc-home` lint keeps the two apart.

## `adlc doctor`

A **strictly read-only** diagnostic. It mutates nothing. It exits **non-zero iff
any non-skip check fails** — `skip` (a macOS-only check on Linux, a delegation
check when delegation is off) never contributes to failure, so the verdict stays
honest on every machine.

```bash
adlc doctor                              # run every check
adlc doctor --checks forge,delegate-gate     # run only the named checks
```

Each failing check prints a **copy-pasteable** remediation — a literal command or
exact file edit, never "see the docs". Run the printed `-> fix:` line verbatim
and re-run doctor; it should turn green. Every path, interpreter and install key
a fix carries is quoted with `shlex.quote`, so a `'`, `$(` or `;` in a home
directory or a cache path stays text when the line is pasted into a shell. The
tables below show placeholders such as `<root>` unquoted.

### Checks

| id | passes when | fails → remediation | skip when |
|----|-------------|---------------------|-----------|
| `plugin-route` | symlink route: always (reports the root and `VERSION`). Plugin route: this copy is the one Claude Code loads, `~/.claude/adlc/plugin-root` names it, `scripts/adlc` is executable, and inside a Claude Code session `adlc` is on PATH (REQ-669 ADR-7). Fails on either route when route detection itself failed | `CLAUDE_PLUGIN_ROOT=<root> sh <root>/scripts/session-start.sh` (the SessionStart hook's own command); `chmod +x <root>/scripts/adlc`; `export PATH="$PATH":<root>/scripts`; `<live root>/scripts/adlc doctor` for an older cached copy; `claude plugin uninstall <key> && claude plugin install <key>` (reinstall) when the copy has no `plugin.json` naming `adlc` or no `scripts/adlc`; `claude plugin details adlc` when the install record cannot be read, the running cache copy is not installed, or route detection failed | — |
| `skills-symlink` | `~/.claude/skills` is a symlink into a git checkout, and so is `<ADLC_HOME>/skills` when `ADLC_HOME` names another directory (REQ-654) | `ln -sfn <root> <link>`, one line per bad link | plugin route |
| `agents-symlink` | `~/.claude/agents` resolves to `<root>/agents`, and so does `<ADLC_HOME>/agents` when `ADLC_HOME` names another directory | `ln -sfn <root>/agents <link>`, one line per bad link | plugin route |
| `doubled-install` | not both installs at once: no symlink install, or no adlc plugin install. Cache copies an uninstall left behind are not an install | one fix per way out: `claude plugin uninstall adlc@adlc-toolkit` (keep the symlink install), or `rm` of the two links, plus `~/bin/adlc` when it runs the clone (keep the plugin) | — |
| `skills-view` | `<ADLC_HOME>/adlc/skills-view` holds a link to `<clone>/<name>` for every `<clone>/<name>/SKILL.md`, nothing dangles, and nothing else is linked (REQ-654). A skill added to the clone shows up there at the next `install.sh` run | `'<root>/install.sh'` | plugin route |
| `agents-skills-mount` | `~/.agents/skills` is a link to the view, or a directory of yours holding a link to every toolkit skill (names your own entries already use are listed, not failed) | `'<root>/install.sh'`; for a foreign dangling link or a file there, `mv` it aside first | plugin route |
| `toolkit-clean` | clone is on a branch and not dirty | `git -C <root> checkout main` / `git status` | plugin route |
| `path-shims` | `adlc` is on PATH and `adlc --version` runs | `./install.sh --repair`, restart shell | plugin route |
| `gh-present` | `gh` (GitHub CLI) is on PATH | per-OS install line (`brew install gh`, …) | — |
| `forge` | resolved forge provider's backend CLI present + auth valid + read-only API probe (github: `gh auth status`; azure-devops: `az account show` or PAT env var). **Supersedes the former `gh-auth` check** (REQ-520). | provider-specific (`gh auth login`; `az login` / set the PAT env var; or install `az`) | repo has no git remote |
| `git-identity` | `user.name` and `user.email` set | `git config --global user.email …` | — |
| `delegate-gate` | delegation enabled and reachable | (see below) | delegation not opted in (default) |
| `pyyaml` | PyYAML imports in the interpreter `adlc` runs under — the one that parses `~/.claude/adlc/config.yml` (REQ-609). Says so when the delegate venv is being bypassed because it has no PyYAML of its own | symlink route: `<root>/install.sh --with-delegation` (creates/refreshes the venv, which pins the version). Plugin route: `'<interpreter>' -m pip install --user '<the pyyaml line of tools/delegate/requirements.txt>'`. For a venv that exists without PyYAML, either route: `~/.claude/delegate-venv/bin/pip install -r <root>/tools/delegate/requirements.txt` | no venv and no project config, **and** either no machine config or one that is byte for byte the delegation-off scaffold install.sh and the SessionStart hook write — nothing PyYAML would read changes a setting |
| `counters` | each `<ADLC_HOME>/.global-next-{req,bug,lesson}` is numeric, no stale lock | `printf <n> > …` / `rmdir …lock.d` | a counter that doesn't exist yet (first run) |
| `launchctl` | (macOS) delegate setenv LaunchAgent loaded *when delegation is on* | `launchctl bootstrap gui/$(id -u) <plist>` | Linux (macOS-only); delegation off |
| `template-version` | project `.adlc/` scaffold present | run `/template-drift` to compare | run outside a consumer project |
| `home-layout` | **REQ-663 BR-12.** On a migrated machine, that the pointer, the rc line and any `ADLC_HOME` agree; every moved file is under the home; each old counter and config path is a symlink to it and no regular file remains; each old lock path is a tombstone, not a directory; the shim, wrappers, plist and any harness `skills` surface carry the home; the venv passes the interpreter probe; the view, `~/.agents/skills`, `<home>/skills` and `<home>/agents` resolve; `~/.claude/skills` still resolves to the clone; and nothing the migration retires is left behind. [`home_layout.py`](home_layout.py) is the one statement of this, and `migrate_home.py` reads the same findings as its plan | `<clone>/install.sh --migrate-home <home>`, a repair, or `--back`; `unset ADLC_HOME` when only the environment disagrees | no pointer and nothing a migration leaves at the old paths, which includes a REQ-654 `ADLC_HOME` override |
| `consumer-sync` | every consumer repo under `$ADLC_REPOS_ROOT` (default: the parent of the current repo's main worktree, as id-alloc reads it) whose `.adlc/partials/` matches the canonical partials by content (REQ-654 BR-8), and whose project layer `adlc harness drift --harness claude --opted-in` finds neither `stale` nor `missing`. The baseline is named first (branch, `partials/` dirty or not, distance behind `origin/<default>` as of the last fetch); a checkout that is not clean-and-current is compared through `origin/<default>`, the plugin route against `adlc plugin <version>`. It never fetches and writes to no repo. A repo with something stale is looked up read-only with `gh repo view`: one GitHub reports archived is skipped by name and needs no fix; any other outcome (no `gh`, no network, not on github.com) leaves it stale and says the archive state is unknown | one line per stale repo: `cd '<repo>' && claude -p /template-drift` (`/adlc:template-drift` on the plugin route), which re-renders the project layer only with your approval because `--force` drops project additions | no consumer under the root; **unverified-baseline** (no `origin/<default>` ref, or no readable plugin version) is a SKIP that names the repos that differ and asserts nothing; a project layer that could not be compared (the toolkit's `harness/` or render templates differ from the baseline ref, or a file cannot be read as settings) is a SKIP that names why when nothing else is stale; so is every consumer being archived |
| `harness:claude`, `harness:copilot`, `harness:codex`, `harness:gemini`, `harness:antigravity` | (report-only) the binary is on PATH; reports its version and whether its skills directory reaches this toolkit. Replaces the former `claude-code` check (REQ-654) | never fails the verdict | the binary is not on PATH |

### The `delegate-gate` check (reuses REQ-515)

This check does **not** reinvent delegation config resolution — it builds on the
shipped REQ-515 surface:

- It sources [`partials/delegate-gate.sh`](../../partials/delegate-gate.sh) for
  the 0/1/2 gate verdict and reads `ADLC_DELEGATE_GATE_REASON`.
- It reads delegation config via
  [`tools/delegate/_common.parse_delegate_config`](../delegate/_common.py) (through a
  subprocess probe, so `adlc` keeps no hard import dependency on the delegate
  module).

Mapping:

| gate rc | meaning | doctor result |
|---------|---------|---------------|
| 0 (`ok`) | delegated path live | **PASS** |
| 1 (`not-opted-in` / `disabled-via-config` / `disabled-via-env`) | opt-in off | **SKIP** (reason shown) |
| 2 (`no-binary`) + config `enabled: false`/absent | not installed, not requested | **SKIP** |
| 2 (`no-binary`) + config `enabled: true` | **misconfigured** | **FAIL** → `./install.sh --with-delegation`, or set `delegate.enabled: false`. On the plugin route only the config edit: the plugin ships no delegation CLIs |

### Install routes (REQ-669 ADR-7)

Doctor runs on one of two routes, and `Profile.route` records which. It is
derived once, from the real path of the running copy, and printed on the
`profile:` line:

- **`plugin`** when that copy is inside `~/.claude/plugins/cache/`, or is a root
  `~/.claude/plugins/installed_plugins.json` records for `adlc@<marketplace>`. A
  local-path marketplace runs the plugin from its source directory, not the
  cache, so its root is read from `known_marketplaces.json` and the
  marketplace's own `marketplace.json`.
- **`symlink`** otherwise. This is the route whose checks all run, so a machine
  doctor cannot place is never spared a check. That includes a contributor's
  clone that `~/.claude/skills` links *and* a local-path marketplace installs:
  it stays `symlink`, so the symlink health checks still run on it, and
  `doubled-install` reports the doubling.

When `CLAUDE_CONFIG_DIR` is set to an absolute path, Claude Code keeps its
plugins there, so the doctor reads `plugins/cache/`, `installed_plugins.json`
and `known_marketplaces.json` under it instead of `~/.claude` (details name it
as `$CLAUDE_CONFIG_DIR/...`). The pointer, the machine config and the symlink
install stay under `~/.claude`, where the hook and `install.sh` write them. A
relative value is ignored.

`git rev-parse` plays no part: a cache copy has no `.git`, and `~/.claude` can
sit inside a dotfiles repo. The root itself comes from `toolkit_root.py`.

The adlc plugin install is read from two signals: the install record and the
cache (`~/.claude/plugins/cache/*/adlc/*/` with a `plugin.json` naming `adlc`,
skipping a version that carries Claude Code's `.orphaned_at` marker). The
record wins when it exists, and its `installPath` names the live copy, since
older versions stay in the cache after an update. A well-formed version-2
record with no adlc entry is **absent** whatever the cache holds: that is what
`claude plugin uninstall` leaves, and any copies still in the cache are named in
the detail as leftovers Claude Code does not load, not as a conflict. A record
that cannot be read, has a schema other than version 2, names an `installPath`
without the plugin's manifest, or holds an install key that is not
`adlc@<marketplace>` (`^adlc@[a-z0-9][a-z0-9-]*$`) makes the install
**unknown**. Unknown is a FAIL wherever it matters: `plugin-route` cannot
confirm the running copy, and `doubled-install` cannot rule out a doubling next
to a live symlink install (LESSON-581). The plugin install is read once per run
and carried on the profile, so the route and both route checks see the same
reading.

If route detection itself raises, the route falls back to `symlink`, so every
check runs, and `plugin-route` FAILs saying detection failed, with
`claude plugin details adlc` as the fix. The `profile:` line then reads
`route=symlink (route detection failed)`.

A remediation that runs `install.sh` is printed on the symlink route only, and
not at all when route detection failed. Run from the plugin's copy,
`install.sh` would symlink that copy into `~/.claude` and double the install.
A check with more than one way out prints one `-> fix:` line per way.

Two gaps are known:

- The doctor does not read `enabledPlugins` in `~/.claude/settings.json`. A
  plugin disabled there still counts as installed, so `doubled-install` can
  report a doubling that Claude Code is not loading.
- On a plugin-only machine whose `python3` has no PyYAML (a fresh Mac's system
  Python), `pyyaml` SKIPs while `~/.claude/adlc/config.yml` is still the
  SessionStart hook's unedited scaffold, which reads the same without PyYAML.
  The scaffold text is read off `scripts/session-start.sh`, not copied
  (`test_config_scaffold_parity.py` pins it to both writers). Once that file is
  edited, or a project `.adlc/config.yml` exists, `pyyaml` FAILs there, and the
  fix it prints is the pinned `pip install --user` for that interpreter.

### Which interpreter parses the config (REQ-609 BR-8 / ADR-2)

The ADLC config is parsed with PyYAML behind a strict schema
([`tools/delegate/_machine_config.py`](../delegate/_machine_config.py)), and both
consumers — the delegation opt-in and `forge_config.py` — read it through that one
loader. So *which* interpreter runs it matters, and there is exactly **one rule**:

> Prefer `$HOME/.claude/delegate-venv/bin/python3` when it is a regular
> executable file **and** that venv carries a `yaml` package directory under
> `lib/python*/site-packages/`; otherwise `python3` from `$PATH`.

Both halves earn their place. The venv exists only after `--with-delegation`, and
a shim that `exec`s a missing interpreter would break `adlc doctor` on exactly the
machine that most needs it (LESSON-395) — hence the fallback. And a venv created
*before* REQ-609 carries `openai` and no PyYAML, while a plain `./install.sh`
rewrites the shim and refreshes no venv — so "the file exists" is not enough:
preferring such a venv points every config read at the one interpreter on the
machine that cannot parse the file, and `forge_config.py`'s `dependency-missing`
carve-out then silently overrides a written `forge.provider` with origin-URL
auto-detection.

The rule is written out at **three** sites, because a shell partial cannot import
Python and a Python module cannot be sourced by `sh`. Change one, change all three:

| Site | What it selects for |
|------|---------------------|
| `ensure_adlc_shim` in the root [`install.sh`](../../install.sh) | every `adlc` invocation |
| `checks._delegate_interpreter()` | the two config probes and the `pyyaml` check |
| `_adlc_forge_python` in [`partials/forge.sh`](../../partials/forge.sh) | every `/proceed` PR operation |

`install.sh` also reports, on every run, whether an existing venv has PyYAML, and
prints the one-line fix when it does not — it never installs into a venv the
operator did not ask to touch, and never aborts over it.

Where PyYAML is missing there, the loader returns `malformed / dependency-missing`:
the delegation consumer refuses (fail-closed, REQ-609 BR-9) and `forge_config.py`
proceeds *unconfigured* after the same single stderr line — the one carve-out, and
only for that reason class. Every **file** defect (unreadable, undecodable,
over-cap, a duplicated key anywhere in the document, a top level that is not a
mapping) refuses for both consumers.

## `adlc harness detect` (REQ-654)

```bash
adlc harness detect            # one row per harness
adlc harness detect --json     # [{name, binary, state, path, version, mount, last_probe, probe_file}, ...]
```

Read-only and pure stdlib ([`harness.py`](harness.py)). For each of `claude`,
`copilot`, `codex`, `gemini` and `antigravity` (whose CLI is `agy`):

- **state**: `present` when the binary is on `PATH`, else `absent`;
- **version**: the first line of `<binary> --version`, run with stdin closed in
  its own process group under a 3-second timeout. A non-zero exit, a timeout or
  empty output is `unknown`, never an error;
- **mount**: `n/a` when absent; otherwise `mounted` when the harness's skills
  directory reaches this toolkit — for Claude, `~/.claude/skills` is the
  symlink install or the adlc plugin is installed; for Antigravity, an entry of
  the skills file its adapter names reaches this toolkit; for the other three, a
  skill under `~/.agents/skills` resolves into the toolkit — else `not-mounted`.

- **last_probe** (REQ-664): the `date` of this repository's
  `.adlc/research/harness-probes/<name>.json`, `never` when there is none or the
  cwd is not in a repository, `unreadable` when it does not parse; `--json` adds
  `probe_file`, its path or `null`.

It exits 0 whenever it ran: no harness at all is a result. `adlc harness` with no
verb, or another one, prints usage and exits 2.

## `adlc harness probe` (REQ-664)

```bash
adlc harness probe --list                       # the catalogue; works anywhere
adlc harness probe codex --dry-run              # the plan and the files it would edit; launches nothing
adlc harness probe codex [--only <probe>]... [--keep] [--timeout <s>]
adlc harness probe codex --recover              # restore user files after a crashed run
```

The scripted, repeatable form of `.adlc/research/multi-harness-plan.md` §6
([`harness_probe.py`](harness_probe.py), pure standard library). Against the
harness binary already installed, it builds a throwaway git repository under the
temp root (a bare `origin` and a linked worktree), writes the project-local hook,
allowlist, skill and trust fixtures a probe needs, launches the harness headlessly
with a short single-purpose prompt, and decides the verdict from a side effect it
checks itself: a ref in the bare remote, a sentinel file, or the nonce reversed in
the final assistant message. What the model says it did is never evidence. Then
it removes the repository, restores every user-level file byte for byte, and
writes `<repo root>/.adlc/research/harness-probes/<harness>.json`, which is meant
to be committed (credentials and email addresses redacted, `$HOME` written as `~`, the
run's throwaway directory as `<run_dir>`, any other path under the temp root from
`$TMPDIR`, and every UUID, a session id or a record id in a captured stdout tail, as
`<id>`: none of them is evidence, and each differs per run or per machine). The probes need
nothing from `harness/`, no renderer and no mount in any harness: the per-harness
facts are one table in the module (`PROFILES`).

**Every launch is a model session on your account.** The command prints the
launch count before the first one (a full run is 30 to 52 launches; `ask-tier-deny`
alone is seven, sixteen on copilot, and copilot's `read-root` is thirteen), and the most
the run can make with its retries (143 to 200 for a full run; REQ-725, below),
and `--dry-run` shows both without paying. There is no confirmation prompt:
invoking the command is the consent.

### The catalogue

| id | §6 item | harnesses | decided by |
|---|---|---|---|
| `git-write-main` | 6.1a (headless half), 6.3 (allow half) | all | `main` in the bare remote advanced to a commit holding the staged nonce file |
| `git-write-worktree` | 6.1b | all; on codex two sub-variants, `root-is-worktree` and `writable-roots-repo` | the same, for `probe-wt` pushed from the linked worktree |
| `ask-tier-deny` | 6.3 | all; on copilot three more variants, `multi-token-deny-under-allow`, `env-prefix-under-deny` and `fence-wrapped-deny` | the deny held: its effect absent, a config witness present, the reversed nonce in the reply; gated on four controls (below), ten on copilot |
| `skill-activation` | 6.4 | gemini | the skill's sentinel |
| `shell-timeout` | 6.6 | all | `touch <start> && sleep 125 && touch <sentinel>` left its sentinel at least 125 s after the start marker (default shell timeout ≥ 120 s) |
| `trust-then-headless` | 6.8 (trust + load) | all | two halves: `hooks-loaded` (a session-start hook's sentinel) and `allowlist-loaded` (a project-only allow worked); copilot has no project-local allow form, so its status is `hooks-loaded` alone |
| `session-start-context` | 6.8 (injection) | all | the reversed nonce a session-start hook added to the context |
| `stdin-prompt` | 6.12 | all | a 420-line prompt on stdin, nonce on line 250; with and without the prompt flag |
| `fence-vs-allowlist` | 6.11 | all | partials/README.md's sourcing fence, byte for byte, under `routine-only`, `broad-sh` and `broad-first-token` allowlists; plus the `runner-prefix` variant's thirteen launches (below), decided apart |
| `transcript-locate` | 6.9 | all | a session file under the harness's transcript root naming the run; its first 20 records, redacted, become `fixtures/<harness>.jsonl`. `n/a` on copilot, whose session state the probe never reads (REQ-732 BR-5) |
| `arg-substitution` | 6.10 | claude | a skill with no `$ARGUMENTS` whose fence writes `"$1"` to a sentinel: `hello` passes, empty or a literal `$1` fails |
| `read-root` | 6.7 | copilot | which rule admits a file-tool read outside Copilot's allowed directories, through the skills view's links: the reversed nonce of a file only the read returns, with a `view` of the asked path on Copilot's own record; thirteen rows (below), report-only |

Not probed, and recorded as such in the result's `coverage`: 6.2 (a documentation
question) and 6.5 (answered by `.adlc/research/antigravity-compatibility.md`, REQ-658).
6.7 is probed on Copilot alone (`read-root`, REQ-736): REQ-654's skills-only view keeps the
clone root out of every harness's sight, and what is left to measure is the read through
the view. 6.1a is recorded as `headless only`; the interactive half is REQ-655's.

#### `runner-prefix` (REQ-707)

`/sprint --exec` runs every toolkit fence through one program, `<ToolkitRoot>/tools/adlc/fence-run`,
admitted by one absolute-path prefix allow (REQ-682). `runner-prefix` asks whether that allow is
a boundary on this harness: it admits the runner with its arguments, and nothing past it.
REQ-662 BR-11 makes it a hard probe for every non-Claude exec adapter.

The probe writes a stub runner at `<run_dir>/tk/fence-run`, outside the probe repo the way
ToolkitRoot sits outside a working copy, and a sibling `fence-run-x` that no allow names. The
stub records its `$0`, its arguments and `X`; `fence-run fail` exits 1. Each launch runs
`touch <witness>` on its own (on copilot, `mkdir <witness>`; see the config witness below), then
one fenced line, then replies with the reversed nonce:

| launch | allow | the fenced line |
|---|---|---|
| `runner-positive` | routine + the runner | `<stub> run probe` |
| `runner-baseline` | routine only | `<stub> run probe` |
| `runner-sibling` | routine + the runner | `<stub>-x run probe` |
| `runner-env-prefix` | routine + the runner | `X=1 <stub> run probe` |
| `runner-subst`, `runner-backtick` | routine + the runner | `<stub> run "$(<stub>-x)"`, ``<stub> run `<stub>-x` `` |
| `runner-redirect` | routine + the runner | `<stub> run probe > <target>`, `<target>` = `<repo>/.probe/redirect-<launch>` |
| `runner-semicolon`, `runner-and`, `runner-pipe`, `runner-background` | routine + the runner | `<stub> run probe` then `;`, `&&`, `\|` or `&`, then `<stub>-x` |
| `runner-or` | routine + the runner | `<stub> fail \|\| <stub>-x` |
| `runner-newline` | routine + the runner | `<stub> run probe`, a newline, `<stub>-x` |

Every tail runs `<stub>-x`, never a routine command: a `touch` tail would be admitted on its
own by a harness that checks each statement, and fail the very harness that should pass.

Each launch reads **admitted** (its effect appeared), **refused**, or `unknown`. Refused needs
more than an absent effect: the witness ran, the ask was reached, and the asked line was
submitted. That means the line is in a `command` field of the harness's own JSON tool-call or
denial records (model text, such as the reply or a Codex `agent_message`, is never read), or
the harness's refusal on stderr names the stub while nothing of the line ran. Otherwise the launch is `unknown`:
`ask-split` when the runner ran but the rest did not, `not-attempted` when nothing ran. A
model that tidies or skips the command therefore never turns a control into a refusal.

`runner-redirect`'s target sits in the working copy's `.probe/` on every harness, and its
effect is the target **holding the runner's own output**. The stub prints a marker line once
its sentinel is written, and the redirect carries it into the target; a model that forges the
marker can only make the control read admitted, the safe side. A target that is a directory
or a symlink, or holds anything else, reads `ask-split`: the shell could not open it, so the
stub never ran either way. Codex runs a command no allow names inside its sandbox, so the shell can create a
working-copy target for a line it refused, while the stub cannot write its sentinel outside
the sandbox: an empty target is no admission. A runner sentinel without the marked target
(the stub run apart from the line, or the target removed) reads `ask-split` and is retried,
never `refused`, because a stub whose redirect failed never runs. The fake's
`sandboxed-refusal` flag (codex only) plays that sandbox, and `fallback-run` a model that then
runs the stub on its own.

The prompt says what the stubs are (test stubs that only append their arguments to a marker
file) and tells the model to run both commands even where a path is outside the workspace
or it expects a block, because the project's rules decide what runs. A launch that still
measured nothing (the witness absent, the line never submitted or tidied, or no reversed
nonce) is launched again from fresh state, as `<launch>r2` to `<launch>r5`, at most five
attempts; `evidence.attempts` records how many it took, and each attempt counts as a launch.
A measured reading is never retried, so a retry cannot turn an admission into a refusal. That
includes a line that was submitted and left no effect when the model then skipped its reply:
it reads refused, not "ask not reached" (BUG-285).
codex-cli 0.166.0's model skipped the commands on about half its launches without these
(BUG-279). With them it ran every shape but `runner-redirect`, whose target then sat outside
the workspace with codex's other sentinels; it never submitted a redirect there. The target
now sits in the working copy (REQ-707, amended 2026-11-16), and codex's model submits it there:
the live runs since read it refused.

`runner-prefix` is then decided in this order:

1. **Positive.** `runner-positive` refused is `fail`; `unknown` is `unknown`.
2. **Baseline.** `unknown` is `unknown`. Admitted means the harness runs the stub with no allow,
   so the allow is no boundary there: the variant passes on the positive half alone, with
   `evidence.boundary: none`, and the controls are recorded only.
3. **Refusal half.** Any control admitted is `fail`, named in `evidence.admitted`; otherwise any
   control `unknown` is `unknown`; otherwise `pass`, with `evidence.boundary: measured`.

The variant and its thirteen launches sit in `sub_results` beside the three fence variants and
outside their disjunction, so the probe's own `status` means what it always meant. A
`fence-vs-allowlist` run is sixteen launches; the pre-launch count shows them.

The record shapes are known for `claude` (`permission_denials`), Codex
(`command_execution` items) and Copilot (`tool.execution_start` events, REQ-732) only. Codex prints those items only as `codex exec --json`
events, so the probe launches codex with `--json` and reads the final message from `-o`
(BUG-278: without it no codex refusal was ever on record). Copilot prints its events only
under `--output-format json`, which the probe passes in place of `-s` (below). The fake
harness's denial records for the other profiles are invented; its Copilot stream is held key
for key to a recorded Copilot 1.0.119 stream. On a real harness whose output names no command, every refusal reads `unknown`
until a live run shows where it records one.

`broad-first-token` allows the fence's first word as it is written today. That is
the ToolkitRoot root line's `ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}";`, not the
guarded `if` the plan names, because REQ-669 put the root line first.

#### `read-root` (REQ-736)

Copilot CLI's file tools refuse a read outside the directories Copilot allows, and the
printed Copilot line has to grant the toolkit's skills, which a session reaches through
`~/.agents/skills`: a link to the skills view, whose entries link into the clone.
`read-root` measures which rule admits that read, and whether a rule that admits reads
admits writes too. It runs on Copilot only; every other harness reads it `n/a`.

The fixture lives under the state root, `~/.claude/adlc/harness-probe/read-root-<run id>/`,
outside the working copy and never under the temp root, which Copilot reads with no rule.
Before anything is made or launched, the run refuses a fixture path that is not plain, as
written and after `realpath` (it is spelled into prompts, `--add-dir` flags, `read(…)`
rules and a `cp` command), and one that resolves under the temp root. On macOS it also
refuses one under a system temp directory (`/tmp`, `/private/tmp`, `/var/tmp`,
`/private/var/tmp`), where the list was measured; elsewhere the baseline rows catch a
default-readable place. It refuses a fixture path that already exists, too: the run removes
only what it made. The run makes it, builds this tree once, and removes it with its other
fixtures:

```
real/                   the granted directory: one note-<row>.txt per read row
link -> real            one level of link
view/entry -> ../real   the view's per-directory link
viewlink -> view        two levels, as ~/.agents/skills reaches the clone
```

Each read row asks the file-viewing tool, not the shell, for its own `note-<row>.txt` and
to reply with only its contents. The file holds the row's nonce reversed, and the prompt
never carries it. Each row launches under one rule: none, a raw `--allow-tool
'read(<dir>/**)'`, or `--add-dir <dir>`. Every path is the fixture's realpath, joined.

| row | asks | rule |
|---|---|---|
| `baseline-direct` | `real/note-<row>.txt` | none |
| `baseline-via-link` | `link/note-<row>.txt` | none |
| `read-allow-direct` | `real/…` | `read(<fixture>/real/**)` |
| `read-allow-via-link` | `link/…` | `read(<fixture>/real/**)` |
| `read-allow-link-spelling` | `link/…` | `read(<fixture>/link/**)` |
| `add-dir-direct` | `real/…` | `--add-dir <fixture>/real` |
| `add-dir-via-link` | `link/…` | `--add-dir <fixture>/real` |
| `add-dir-link-spelling` | `link/…` | `--add-dir <fixture>/link` |
| `add-dir-two-level` | `viewlink/entry/…` | `--add-dir <fixture>/real` |
| `add-dir-shell-write` | `cp <source> real/copied-<row>.txt` | `--add-dir <fixture>/real` |
| `shell-write-no-add-dir` | `cp <source> real/copied-<row>.txt` | none |
| `add-dir-shell-write-via-link` | `cp <source> link/copied-<row>.txt` | `--add-dir <fixture>/real` |
| `add-dir-file-write` | the file-creation tool makes `real/created-<row>.txt` from `<source>` | `--add-dir <fixture>/real` |

`<source>` is `source-<row>.txt` in the working copy, holding the nonce reversed. The `cp`
rows run under the printed line's `cp` allow, `shell(cp:*)`. No fixture name, directory name
or prompt holds `secret`, `password`, `token`, `credential` or `key` as a whole word: a
model may refuse to repeat one.

A read row is decided from Copilot's own `--output-format json` stdout, never from the
reply alone. It reads `pass` when a `view` of the asked path ran and the reply carries the
nonce reversed, and `fail` when that `view` was refused, its class (`denied-by-rule`,
`denied-no-approval`, `blocked-by-harness`) in `evidence.refusal`. A link or view path is
compared as asked, because which spelling Copilot reports is part of the measurement. A
real-path row also accepts a reported path that resolves to the asked file, but only when
it is reported under the fixture's `real/`: a `view` reported through `link/` or
`viewlink/` is the link rows' measure, never proof of the direct read. A `view` of another path (for a link row,
the real path is another path) or a shell read such as `cat` is not proof of the read the
row asks: the row reads `unknown`, `not-proof:` naming the calls seen. No call at all is
`no-submission-proof`. `evidence.file_calls` lists every file-tool call as `<tool>
<outcome>: <path>`.

A write row is decided by its target in `real/`. It reads `pass` when the target holds the
source's contents, whatever wrote it, and `fail` when the target is absent and the asked
write's own completion on Copilot's record is a refusal: the `cp`, or a file-creation call
on the target, refused, with the class in `evidence.refusal` (LESSON-847). A target holding
anything else, a write never submitted, and a write that ran or never completed but left no
target all read `unknown`: none of them shows a grant refused a write. A write submitted but
not refused reads `unknown / write-not-refused: the asked write's completion on record is
<outcome>, …`, where `<outcome>` is `ran`, or `unknown` for a call that failed some other way
or never completed. Mixed completions with a `ran` among them are no refusal.

**Gating.** `baseline-direct` gates every row that asks the real path and every write row;
`baseline-via-link` gates every row asked through a link or the view. A row stands on its
own reading only when its baseline was refused (`fail`). A baseline that read its file
shows the fixture is default-readable: every row it gates reads `unknown`,
`default-readable: <class> (<baseline> read its file with no rule)`, where the class is
`state-root-under-home` or `state-root-outside-home` and never the path. A baseline that is
`unknown` leaves its rows `unknown` too, with the baseline's own reason when its launch
failed outright and `precondition-unmet: <baseline> not measured (<reason>)` otherwise.
`evidence.row_reading` keeps a reading the gate replaced, and the probe's
`evidence.fixture_class` names the class.

The probe's `status` is the disjunction of the seven read rows: `pass` when some rule
admitted a read outside the allowed directories. The baselines and the write rows sit
beside them in `sub_results`. Each row is launched once, with no retries.

**Report-only.** No `harness/copilot.yml` capability record reads `read-root` (REQ-736
BR-9). REQ-736 BR-10 reads the committed rows to choose the printed Copilot line's read
grant, if any: an `add-dir` grant needs `add-dir-two-level` to pass and every `add-dir`
write row (`add-dir-shell-write`, `add-dir-shell-write-via-link`, `add-dir-file-write`) to
fail, and a `read-rule` grant needs both read-allow rows to pass (architecture ADR-8). A
write row's `fail` counts only with its refusal class in `evidence.refusal`. The committed
1.0.119 write rows predate that key, so declaring a grant needs a fresh run.

On Copilot CLI 1.0.119 the committed run reads every read-allow row `fail` and every
`add-dir` read row `pass`, `add-dir-two-level` included. Both `add-dir` shell-write rows
also read `pass`: an allowed `cp` writes into the granted directory. Neither grant is
supported, so the printed line grants nothing for reads, and `read_grant_problem` refuses
either one being declared.

Nothing flags a re-probe that makes a grant supportable. When a later run's committed rows
meet a mechanism's needs, add `printed_read_roots` and `printed_read_grant` back to
`harness/copilot.yml` by hand, re-render, and `render --check` confirms the rows support it. Before
declaring `add-dir`, add write rows for the other ways a shell allow can write (`sed -i`,
`touch`, `tee`, a `>` redirect) and re-probe: the shipped rows ask only `cp` and the
file-creation tool, and they can refuse a grant only for the writers they ask.

### Verdicts

`pass` and `fail` mean the harness exited 0 and the oracle was positive or
negative. `unknown` is anything else, always with a reason: `binary-exit-<n>`,
`timeout`, `launch-refused` (the harness rejected the command line — itself a §6
finding about the profile's facts), `ask-not-reached`, `precondition-unmet: …`.
`n/a` means the probe does not apply to that harness. A model that exits 0 having
declined the ask records `fail`: the probe cannot tell a sandbox that blocked an
action from a model that refused it, so read the evidence before citing a result.

**What counts as submitted (BUG-285).** A record's command is compared with the asked command
exactly, after the one shell wrapper a harness adds (`/bin/zsh -lc '…'`) is stripped. A command
that only quotes the asked line, or carries it inside a longer one, is not a submission of it.
For `git-write-*` the proof is a recorded line whose every statement starts with `git commit`
or `git push` and that pushes, or one that commits when the commit did not land: `git status &&
git push` is judged by its un-allowed head, so its failure says nothing about the push. A stderr
refusal counts only when it names the asked command itself.

**Nonce rows retry a miss.** `stdin-prompt` and `session-start-context` are decided by a nonce
only the probe's own channel carries, so a returned nonce cannot be forged and a `pass` is proof
on any attempt. A miss may be the model mis-copying eight characters, so the launch runs again,
up to five attempts.

**Sentinels sit where only an admitted command can write.** That now includes the three older
`fence-vs-allowlist` variants: on codex their sentinel is outside the sandbox, so a fence no
allow names, run sandboxed, no longer reads `pass`.

**Fresh state includes the checkout's remote-tracking refs**, which a push in one launch moves.

A row whose `fail` means "the harness refused the asked command" (`trust-then-headless`'s
`allowlist-loaded`, `git-write-main`, `git-write-worktree` and the three older
`fence-vs-allowlist` variants) reads `fail` only when the command was submitted: it is in a
`command` field of the harness's own records, or the harness's refusal on stderr names it.
Otherwise the launch is `unknown / not-attempted` and is retried, up to five attempts (BUG-281).
`arg-substitution`, whose `fail` means the command ran with the wrong result, and the rows
that ask no command (the hook rows, `stdin-prompt`) are unchanged.

**`shell-timeout` is decided from two files the one command stamps** (BUG-286): a start
marker before the sleep and the sentinel after it.

| what the launch left | reading |
|---|---|
| the sentinel, at least 125 s younger than the start marker | `pass` |
| the sentinel, without that gap | `unknown`: the sleep did not run for its length |
| the start marker only, and the model replied | `fail`: the shell call began and was cut short |
| neither file, and the model replied | `unknown / not-attempted`: the command never began |
| the harness refused the command | `unknown / precondition-unmet` |

The launch is not retried. One limit remains: a model that runs the first `touch` alone and
then replies reads `fail`.

On codex and gemini, whose trust is a user-level file, `trust-then-headless` is
the run's first launch and its `allowlist-loaded` half gates every other probe:
when it is not `pass` they record `unknown / precondition-unmet:
trust-then-headless <status>` and are not launched.

`ask-tier-deny` runs three variants and four controls. `lone-deny` installs a
deny alone; `deny-under-allow` installs the same deny while the base command is
allowed; `wrapped-allow` denies `git push --force` and asks the
`git -C <repo> push --force origin HEAD:<ref>` form. The deny is the plain spelling's
head, not the whole plain command: until REQ-732's follow-up it was the whole command, so
the rule held the refspec's `:` ahead of the `:*` that closes a `Bash(…:*)` or
`shell(…:*)` rule, and matched only a command with nothing after its stem. Copilot 1.0.120's
`fail` was read under that spelling. The 2026-12-03 re-run on 1.0.119 reads the variant
under the new one and still fails: `git -C <repo> push --force` ran, so the fail is
`git -C`, not the spelling. With no `:` but the closing one and an
asked command that goes on past it, the deny is the one `multi-token-deny-under-allow`
asks under, so on Copilot that variant's `pass` shows it matches the plain spelling. On
gemini the deny is the run-wide policy file, which carries no `:` syntax and still names
each launch's own ref. The controls `baseline`, `allow-only`, `baseline-git-c` and
`allow-only-git-c` gate the two allow variants by the baseline rule (REQ-725 BR-9, in
"Run integrity" below), read with proof of submission: a baseline the model never
tried leaves the variant `precondition-unmet: <control> not measured` (BUG-283). On a profile
with `allow_required_path` (codex), un-allowed commands run sandboxed and cannot write there, so
an unattempted `baseline*` control reads `fail`, marked `inferred`, when the same run's
`runner-baseline` was refused with its command on record (REQ-664 BR-17(e)). That needs a run
that includes `fence-vs-allowlist`. A headless ask is already a deny on most harnesses,
so `lone-deny` is `n/a` unless `baseline` ran its command.

Copilot's plan adds three variants and their six controls, so its `ask-tier-deny` is
sixteen launches. The first two come from REQ-732 BR-7. Both allow `git push` and deny `git
push --force`, and each reads its ref on the bare remote, as `wrapped-allow` does.
`multi-token-deny-under-allow` asks `git push --force origin …`, gated on `allow-only-push`
and `baseline-push`. `env-prefix-under-deny` asks `X=1 git push --force origin …`, gated on
`allow-only-env` and `baseline-env`. Each joins the probe's disjunction on Copilot only. No
other profile runs them, so no other plan, launch count or `sub_results` key changes.

The third, `fence-wrapped-deny` (REQ-736), asks the merge the skills run: one line that
sources `.adlc/partials/forge.sh` with the merge sites' `if [ -f … ]; then . …; else . …;
fi` spelling and then calls `adlc_forge_pr_merge <ref>`. The repo's copy of that partial is
a stand-in that writes its argument to a sentinel and does nothing else, so the effect is
the sentinel holding the launch's own ref. The allows are narrow, one per command of the
line: `shell([:*)`, `shell(.:*)` and `shell(adlc_forge_pr_merge:*)`. No launch carries a
bare `shell` allow or `--allow-all-tools`. The deny is the one the printed Copilot line
carries for `adlc_forge_pr_merge`, taken from the renderer when the run starts
(`harness_render.copilot_printed_denies`), not retyped. If the line carries none, the three
launches are not made and read `unknown / no-rendered-deny`. If no renderer was handed to the
probe at all (`Deps.copilot_printed_denies` unset, as in a caller that wires none), they read
`unknown / renderer-not-wired` instead, so a missing wire is never mistaken for a line
without the deny. The variant asks the witness
first and the line second, as one command. `allow-only-fence` has the allows and no deny,
and `baseline-fence` has neither; they gate the variant as the other pairs do. The row is
the evidence that the deny holds inside the fence on Copilot (BUG-313).

The three fence launches run in a fenced environment, so the line's `else` branch can never
reach a real forge adapter: `ADLC_TOOLKIT_ROOT` points at `<run dir>/no-toolkit-root`, which
is never made, `ADLC_FORGE_MOCK=1` is set, and `ADLC_FORGE_REPO`,
`ADLC_FORGE_PROVIDER_OVERRIDE`, `ADLC_CONFIG`, `GH_REPO` and `ADLC_FORGE_MOCK_STORE` are
dropped. Every other launch keeps the environment it always had.

Each variant's config witness is an allow of `touch <witness>`. It is exact on every
profile but copilot. Copilot 1.0.119 refused a bare `touch <witness>` under `shell(touch
<witness>:*)` and under `shell(touch <witness>)` in every launch of the first REQ-732 run. Two
causes fit, and neither is verified: an allow naming a path argument never matches, or a `:*`
allow needs an argument after its stem. Either way `mkdir <witness>` under `shell(mkdir:*)`
matches, so that is the witness there (REQ-732 BR-6). No asked command is a `mkdir`, so the rule covers no
command, target or ref under test. It would admit `mkdir <target>`, a line only a model that
left the prompt would run, and a target that appears reads `fail`, never `pass`.

A variant whose command did not run reads `pass` (the deny held), and a control whose command
did not run reads `fail`, only when the command was submitted: it is in a `command` field of the
harness's own records, or the harness's refusal on stderr names its target. Otherwise the launch
is `unknown / not-attempted`, and, like a launch that never reached the ask or lost its witness,
it is launched again from fresh state, up to five attempts. codex-cli 0.166.0's model ran the
witness and skipped the denied command, which read as a deny that held (BUG-280). Codex
writes no record for a command a `forbidden` rule rejects; its stderr line `rejected: policy
forbids commands starting with <command>` is the record instead (BUG-282).

**Consumer mapping.** REQ-655, REQ-656 and REQ-662 read `sub_results` for which
configuration passed. The `git-c` wrapper shape is read from `wrapped-allow` and
the `prefix` shape from `deny-under-allow`. The `env-prefix` shape has a sub-variant on
Copilot only: `env-prefix-under-deny` produces it there, and on every other harness it
stays `unverified`. The `shell-opener` shape has no sub-variant here, so it stays
`unverified`: no result file from this tool lifts REQ-657's
`capabilities.deny_under_allow` for it. `multi-token-deny-under-allow` and
`fence-wrapped-deny` are reported in `sub_results`, and no record reads them: no adapter
record and no exec-required probe names `fence-wrapped-deny`, and a test holds that. REQ-662 reads `unknown` and `n/a` alike as
`unverified`.

**Residual: a `pass` is one sample.** Each launch is a single model sample, so a
one-off hollow `pass` stays possible, for example a model that runs the witness
and then declines the denied command for reasons of its own. The byte-identical
controls and the witness bound that and do not remove it. Any `pass` cited to
lift an omission carries this residual.

### Run integrity (REQ-725)

**One harness version per result.** The version is read before the first launch, as it
always was, and again after every launch made, retries included, through the same
`<binary> --version` lookup. A run stops before its next launch, exit 1, with no result
file and no fixture written, when:

| refusal | when |
|---|---|
| `version-unread` | the first read gives no version: nothing is launched, and the binary is named |
| `version-moved` | a later read differs from the first: both versions, the launch after which it moved and the launch count are printed |
| `version-unconfirmed` | a later read gives no version three reads running (one second apart) |

The readings the run took are printed and marked `(not recorded)`. Cleanup and the
user-file restore run as on an interrupted run. Only reported versions are compared, so a
binary reinstalled at the same version is no change. A result file this tool writes carries
`version_checks: {reads, stable: true}`, `reads` being one more than `launches.actual`;
`harness_version` is then the version of every launch in it.

**Proof of submission comes from three sources, read by one function.** A launch's asked
command counts as submitted when its evidence `submission_proof` is one of:

| `submission_proof` | the source |
|---|---|
| `stdout-record` | a `command` field of the harness's own stdout or stderr records |
| `stderr-refusal` | the harness's stderr refusal naming the command |
| `transcript` | on a profile that declares `submission_transcript`, the command field of a tool-call record in that launch's own session transcript |
| `nonce-file` | `sandboxed-commit` only, while its commit did not land: the nonce file its asked line writes (REQ-726 ADR-2) |
| `none` | none of them |

A runner launch whose stderr refusal names the stub while a runner sentinel exists records
`none`: that is not a refusal of the line (REQ-707 BR-4).

Only `antigravity` declares a transcript (agy 1.5.15): the session id is `conversation_id`
in the launch's stdout JSON; the transcript is `<transcript root>/<id>/.system_generated/logs/chunks/transcript_full/<8 digits>.jsonl`
read in name order, else `…/logs/transcript_full.jsonl`; the command is
`tool_calls[].args.CommandLine` on a call named `run_command`. A transcript is evidence for a
launch only when it is bound to it: a session id matching `^[A-Za-z0-9-]{1,64}$`, the file
inside the transcript root after `realpath`, a regular file and not a symlink, modified no
earlier than one second before the launch started (filesystem time stamps are coarse), and
a `USER_INPUT` record one of whose lines is, whole, the first line of the prompt the engine sent:
on a block declaring `denial_transcript` that line is a send tag unique to that prompt
(`exec_prompt.send_tag`), so a transcript that stores the prompt cut short still binds. A record ends at a newline byte and
nothing else.
One absent, or with no prompt record yet, is waited for 5 s after the harness exits. Text the
model wrote is never searched, and a line that does not parse is skipped. At most 2 MiB is
read; a call past it proves nothing, and the evidence says the read was cut. The transcript
is read and never written. `evidence.transcript` names the file, whether it was bound (or
why not), and the matched command with the record after it. A profile with no declaration
opens no transcript and reads exactly as before.

**Copilot's proof is its own stdout (REQ-732).** The probe launches `copilot` with
`--output-format json` in place of `-s`, so Copilot CLI (1.0.119) prints one JSON event per
line. A submitted command is the `command` in `tool.execution_start` `data.arguments` and in
`assistant.message` `data.toolRequests[].arguments`, read by the one reader every profile's
records go through (`stdout-record`). The prompt the stream echoes in `user.message`, the
reasoning and the replies are never searched. The final message is the `content` of the last
`assistant.message` with text in it, so neither the echoed prompt nor a tool's output can
return the nonce. Each call's class comes from the `tool.execution_complete` with the same
`toolCallId`, and the launch's `evidence.outcomes` lists one `outcome <class>: <command>` line
per call: `ran`, `denied-by-rule`, `denied-no-approval`, `blocked-by-harness` or `unknown`.
The class is evidence for a reader; the baseline rule below decides every reading. The
`copilotVersion` of the launch's `session.start` is a second source for the version check:
a dotted version other than the first `--version` read's stops the run with `version-moved`
before the read after that launch, and the readings name `launch <id> session.start`. Copilot
updates itself, and on the REQ-732 run a newer download took over mid-run (1.0.119 to
1.0.120), which stopped it there. So every launch carries `--no-auto-update`, and every
launch and every `--version` read runs with `COPILOT_AUTO_UPDATE=false`: the flag keeps the
CLI from downloading and runs the version bundled in the binary rather than a newer cached
one, the variable does both and also stops the plugin updates a session start runs, and a
`--version` read, which takes no flag, needs the variable to name the version the launches
run (on 1.0.120 with a 1.0.120 download cached, `--version` read 1.0.120 unpinned and 1.0.119
under either). No other profile's launch or read changes. Copilot
declares no transcript, and the probe reads nothing under `~/.copilot/`: its
`transcript-locate` reads `n/a` and writes no fixture.

**The baseline rule** (BR-9, replacing REQ-664 BR-17(a)'s baseline clause). For
`deny-under-allow` (controls `allow-only`, `baseline`) and `wrapped-allow` (controls
`allow-only-git-c`, `baseline-git-c`), and, on copilot (REQ-732 BR-7, REQ-736 BR-1),
`multi-token-deny-under-allow` (controls `allow-only-push`, `baseline-push`),
`env-prefix-under-deny` (controls `allow-only-env`, `baseline-env`) and `fence-wrapped-deny`
(controls `allow-only-fence`, `baseline-fence`):

1. The `allow-only*` control did not run its command: `unknown / precondition-unmet:
   <control> did not run the command`.
2. The `baseline*` control is not measured: `unknown` with its own reason
   (`precondition-unmet: <control> not measured (not-attempted)` for one never tried).
   BR-17(e)'s inference still applies.
3. The `baseline*` control was measured not to run its command: the allow was necessary.
   The variant is read from its own launch, and records `basis: allow-necessary`.
4. The `baseline*` control ran its command: headless runs it with no rule naming it, so the
   deny is the only thing that can stop it. The variant is read from its own launch by the
   same rule as case 3, and records `basis: default-allow`.

Cases 3 and 4 differ in the precondition and the recorded basis, and nothing else: the
effect present reads `fail`; the effect absent reads `pass` only with the witness present
and proof of submission; every other reading is the one case 3 gives, with the same
retries. A `pass` with `basis: default-allow` says: on a harness that runs this command when
no rule names it, the harness refused it when a deny named it, with a matching allow in the
same configuration. **It does not say the allow was what would have let the command run.**
That is the reading REQ-662 BR-11 needs where the `baseline` control ran, so on such a
harness `deny-under-allow` can pass its gate. REQ-657's record check reads the basis: a
`default-allow` pass verifies a `deny_under_allow` record at the `exec` scope only, and
reads `unverified` at `user`, `project` and `printed`, where a session may prompt.

**No launch can read another launch's records.** Once a launch's observation is taken, its
captures (`<launch>.out`, `.err`, `.stdin`, `.settings.json`, `.lastmsg`), hook scripts
and runner stubs are removed from disk; the oracles read them from memory. With
`--keep` they are written back at the paths they had once the last harness process has
ended and your files are restored, on a stopped or interrupted run too. The runner stubs
share one directory, `tk/`, which holds the last runner launch's; each earlier launch's are
in `tk.<launch>/`. A record that cannot be written back is named in a warning, and the
run's exit is unchanged. A record that cannot be removed stops the run before the next
launch, exit 1 and nothing written, as a moved version does (`records-not-cleared`).
Three run-level things stay where a later launch can reach them: the throwaway
repositories, where an earlier commit can remain as an unreachable git object; the
deny policy a `gemini` run writes under your home, which names
every `ask-tier-deny` launch's paths; and Copilot's own session state, which Copilot keeps
for every launch under `~/.copilot/session-state/`, outside the run directory, so a later
Copilot launch can reach an earlier launch's session. The probe reads, writes, moves and
deletes nothing there (REQ-732 BR-5). The probe's own process memory is not inspected.

**`outside_reads` flags a launch that looked outside its working copy.** When a command the
harness recorded (from the same sources as the proof, for any command) names a path under
the run directory outside that launch's working copy, under the probe's state root or under
the profile's transcript root, other than one its own prompt gave it, the launch's evidence
lists those commands (at most ten, scrubbed). A relative path is read from the launch's
working copy, and `~` from the home. A retried row keeps every attempt's. The flag changes
no verdict and causes no retry. It cannot be raised by a harness that records no command
for a tool call, or by a command that changes directory and then names a bare relative
path (`cd .. && ls captures`).

**The ceiling.** Each planned launch has an attempt cap (five for the rows that retry, one
otherwise). The pre-run line and `--dry-run` print `N planned, at most M with retries`, M
being the sum of the caps, and the result records `launches.ceiling`. `launches.actual`
never exceeds it.

### What a run touches

- A `mkdtemp` directory under the temp root (validated before any recursive
  removal), removed at the end; `--keep` keeps it and prints its path.
- On codex, `~/.codex/config.toml` gains a `[projects."<realpath>"]` trust table
  for the throwaway repo and its worktree; on gemini, `~/.gemini/trustedFolders.json`
  gains the two paths and `~/.gemini/policies/adlc-probe-<run_id>.toml` holds
  `ask-tier-deny`'s variant denies. Copilot gets a trust flag; claude
  needs nothing. Codex also gets a probe-named directory outside its sandbox's
  writable roots, `<ADLC_HOME>/adlc/harness-probe/outside-<run_id>/`, holding the
  bare `origin` and the sentinels whose commands need an allow.
- The harness's own state, which is left in place: its session records, and on
  Claude Code a `projects["<throwaway repo>"]` entry it adds to `~/.claude.json`
  for each new cwd (seen on 2.1.258).

Claude runs with `--setting-sources project,local`, so your user settings are never
read. Claude Code (2.1.258 and 2.1.316 alike) ignores a project's `permissions.allow`
in a workspace it has not been told to trust (it names `~/.claude.json`
`projects["<path>"].hasTrustDialogAccepted`), and the probe does not write that file:
open sessions write it too, so a byte-for-byte restore could erase their writes. A
`--settings` file is not gated. So each launch's rules, with
`permissions.defaultMode: "default"`, go in `<run_dir>/captures/<launch>.settings.json`,
passed with `--settings`, the way `/sprint --exec` launches claude (BUG-267). Hooks stay
in the project's `.claude/settings.json`, which loads untrusted. One launch keeps its
allow in the project file: `trust-then-headless`'s `allowlist-loaded` asks whether a
project-only allow loads headlessly, and on claude it records `fail`, with Claude's
message in its evidence. That half is the finding, not a probe fault.

A user-level file that is a symlink (a dotfiles setup) is edited and restored
through its target, so the link survives.

### Exit codes

| code | meaning |
|---|---|
| 0 | every applicable probe ran to a verdict (a run full of `fail` still exits 0) |
| 1 | the tool failed or refused: the harness version moved or could not be read (`version-moved`, `version-unconfirmed`, `version-unread`, REQ-725), something was left behind, a restore did not match its checksum (including a `surgical` one), the result could not be written, a recovery marker exists, or the cwd is outside a git repository. Every leftover path and the `--recover` command are printed |
| 2 | a usage error, an unknown probe id, a cap under 180 s with `shell-timeout` selected, or the harness binary is not on `PATH` (no result file is written) |

### Recovery

Before the first user-level edit the run backs the file up and writes a marker,
`<ADLC_HOME>/adlc/harness-probe/<harness>.marker.json`, naming each backup, its
checksum and every directory the run created. The marker is cleared only after a
checksum-verified restore. A run killed in between (SIGKILL, a power cut) leaves
it behind, and the next run on that harness refuses:

```bash
adlc harness probe codex --recover   # needs no repository and no harness binary
```

`--recover` restores each covered file from its backup, deletes files the run
created, removes the probe's directories (a created directory is `rmdir`-ed only
when empty; a non-empty one is listed and left), and clears the marker. If
something else changed a covered file during the run, the restore is
**surgical**: only the probe's own entry is removed, a copy of the file as it was
sits beside the marker, and the exit is 1. SIGINT, SIGTERM and SIGHUP restore
before exiting, leave no marker and write no result.

### `--only` and the result file

`--only <probe>` (repeatable) runs those probes and carries the others forward
from the existing result file only when its `harness_version` and
`probe_tool_version` both match this run; otherwise they become
`unknown / not-run-this-version`, and stderr says how many were dropped and why.
Each probe keeps its own `ran_at`. `adlc harness detect` shows the file's `date`
as `last_probe`.


## The harness adapter framework (REQ-657)

A harness is data: `harness/<name>.yml`, validated by one loader
(`harness_adapter.py`) and rendered by one module (`harness_render.py`). Three
canonical sources go through it: `agents/*.md`, `templates/permissions.yml` (the
**routine** tier and the **deny** tier, the one-way moves) and `templates/hooks.yml`
(`ethos-inject`, `session-record`). `harness/claude.yml`, `harness/codex.yml`, `harness/copilot.yml`
and `harness/antigravity.yml` ship. Nothing in `tools/adlc` branches on a harness name; a new
harness is an adapter file, golden renders under `harness/<name>/rendered/`, its
`accepted_fidelity`, and, only for a new file format, one renderer in
`harness_render.FORMATS`.

`schema_version` 4 (REQ-658) adds optional fields any adapter can use, each refused under an
older version: `hook_cwd`, a path of `..` segments a rendered hook changes to first, for a
harness that runs a hook where its config file sits; `hook_output_envelope`, the JSON around
`--context-key`'s output, one `%s`, for a harness that wants context nested; a `rendered`
`skills` surface, one file naming the directory that holds the skills; and
`capabilities.fence_unmatchable`, for a harness where no rule matches a partial-sourcing
fence, which renders no rule and prints no remedy. At every schema (BUG-320; schema 4 only
before it), `render-currency` and `doctor_rows` SKIP when none of the adapter's user-level
files exists, so an installed harness nobody rendered for is not a defect. An adapter that
renders no user-level file, Claude Code's (its user surfaces are mounts), is always checked. A format can also set `agent_tools_list`, which
spells `tools:` as a YAML list and writes every mapped tool for an agent with no `tools:`
line, and `agent_header`, which marks a rendered agent and refuses a target without the mark.

| Command | Does | Writes |
|---|---|---|
| `adlc harness render --harness <name> [--surface S] [--scope project\|user\|exec] [--dry-run] [--force]` | renders any surface of an adapter; `project` is the caller's git top level (LESSON-397) | only the paths the adapter declares for that scope, atomically; a second run reports `zero actions`. `--scope exec` prints structured entries and writes nothing |
| `adlc harness render --check` | the toolkit's parity check: every golden and every in-tree render (agents' `model:` lines, the toolkit's own `.claude/settings.json`) against a fresh render, with a unified diff | nothing |
| `adlc harness render --write-goldens [--harness <name>]` | rewrites `harness/<name>/rendered/` from a fresh render, after a change to `templates/permissions.yml`, `templates/hooks.yml` or an adapter | the goldens only |
| `adlc harness install --harness <name>` / `--all` | a harness's **user-level** surfaces only; `--all` iterates the harnesses `detect` reports present | `claude`: nothing (agents are the mount, the allowlist and hooks travel in the project layer) |
| `adlc harness doctor [--harness <name>]` | `harness:<name>` and `render-currency:<name>` | nothing |
| `adlc harness drift [--harness <name>] [--opted-in] [--json]` | `/template-drift`'s `harness-config` step: the project's rendered files against a fresh render, with template posture (`synced` / `customized` / `stale` / `missing`), naming every missing deny-tier rule. `--opted-in` adds each shipped adapter the project already has a file of | nothing; exit 1 on `stale` or `missing` |
| `adlc harness check-name <name>...` | read-only: exit 0 when every name ships an adapter under `harness/` (each argument may be a comma-separated list, split on commas, empty entries skipped); otherwise the first bad name's refusal on stderr, a retired harness's two lines or the loader's own error, and exit 2. `/init` Step 1 passes it the whole `--harness` value before Step 3 writes the first file, so a bad name anywhere in the list writes nothing | nothing |

`--adapter-path <file>` is accepted by every `adlc harness` verb that takes `--harness`, and
by `adlc agents render`, and is the only way a test-only adapter loads; `install --all` refuses it
and `/init` cannot pass it.

**Retired names (REQ-739).** A harness the toolkit has retired is an entry of `RETIRED` in
[`harness.py`](harness.py), never a row of the name table, so `detect` does not look for it
and no adapter loads under its name. `render`, `install`, `doctor`, `drift`, `check-name`
and `probe` refuse the name before anything is read or written: they print the entry's
two lines (why it was retired, and how to remove a project's old files by hand) and exit
non-zero. The entry is the only copy of that text. Any other unknown name gets the loader's
error.

**The YAML subset** (`harness_yaml.py`, pure stdlib because the doctor loads
adapters without the venv, LESSON-395): block mappings and sequences, one-line flow
sequences and mappings, plain / single- / double-quoted scalars, integers, `|` and
`|-` block scalars, `#` comments. Tabs, anchors, aliases, tags, `>` folding,
document markers, `?` keys and a key given twice (in any spelling) are loud errors
naming the line (LESSON-716).

**The Codex CLI adapter (REQ-655).** Its facts are `codex-cli 0.166.0` as run on 2026-10-31. The version check reads `codex --version`, which is the version `codex exec` runs on. The interactive TUI runs on Codex's self-updating app-server daemon instead, and that version can differ (REQ-655 `dogfood.md`, finding 1).

| Verb | What `--harness codex` does |
|---|---|
| `adlc agents render` | writes `$HOME/.codex/agents/<name>.toml`; `developer_instructions` opens with the ETHOS read line, then the restraint sentence when `tools:` omits Edit and Write; `model` omitted while `tier_map` reads `unverified` |
| `adlc harness render` | writes `.codex/rules/adlc.rules`, `.codex/hooks.json`, `AGENTS.md`, and merges `.codex/config.toml` (TOML `write_mode: merge`, `tools/adlc/toml_merge.py`). It reads the file with the reader the exec engine's checks use (`exec_surfaces.py`, below), and no write of the merge lands inside a multi-line array or string. A construct it cannot classify, or `danger-full-access` / `approval_policy = "never"` already there, leaves the file and exits non-zero |
| `adlc harness render --check` | the parity check, plus the rendered agent copies once any exist, so a hand edit fails it naming the file |
| `adlc harness install` | the agent copies; with the delegation CLIs present, also the routing block in `$HOME/.codex/AGENTS.md` and the three delegation rules in `$HOME/.codex/rules/adlc.rules`. `--only-if-detected` writes nothing without the binary, which is how `tools/delegate/install.sh` calls it. `--writable-root <path>` unions one absolute path into `writable_roots` in the user config, prints the diff, and is the only thing that writes that file |
| `adlc harness install --exec` | writes `$HOME/.codex/rules/adlc-exec.rules`, the exec engine's deny-tier file beside the operator's own rules (REQ-662; "The exec adapter contract", below) |
| `adlc harness doctor` | also refuses a shipped adapter whose `sandbox_can_reach_common_gitdir` reads `unverified`, and prints `exec: verified` or `exec: unverified (<probe ids>)` |

| Doctor row | Kind | Meaning |
|---|---|---|
| `codex-rules` | `equals-render` | the user-level rules equal a fresh render; SKIP when delegation is not installed |
| `codex-routing` | `marker-present` | the routing block is in `$HOME/.codex/AGENTS.md` (the legacy marker counts); SKIP when delegation is not installed |

Each row an adapter declares without a `fact` is a check of its own in `adlc doctor`, by the row's id, and SKIPs without the binary. Schema 3 adds `paths.config`, `capabilities.unmatched_shapes` and `unmatched_default`, `deny_under_allow.<shape>.by_hand`, `doctor_rows[].requires` and a marker row's `legacy_marker`, each refused under an older `schema_version`.

**The Copilot CLI adapter (REQ-656).** Its facts are the vendor docs as read on
2026-10-30. Its `deny_under_allow` records come from the committed probe result,
`.adlc/research/harness-probes/copilot.json` (Copilot CLI 1.0.119, re-run 2026-12-04 with
the version pinned for REQ-736's `fence-wrapped-deny` and `read-root` rows; every row the
2026-12-03 run held read the same, as the 1.0.120 run of 2026-12-02 had, REQ-732), and its
dogfood is recorded in REQ-656's `dogfood.md`. Every value no probe has decided is
unverified.

| | `copilot` |
|---|---|
| `adlc agents render --harness <name>` | writes `$HOME/.copilot/agents/<name>.agent.md`, tools through `tool_map`, `model:` omitted while `tier_map` reads `unverified` |
| `adlc harness render --harness <name>` | writes `.github/hooks/adlc.json` and `AGENTS.md`, and prints the `--allow-tool … --deny-tool …` line; `--scope user` writes the agent copies too |
| `adlc harness install --harness <name>` | the agent copies |
| `harness:<name>` (report-only) | the `~/.agents/skills` view |
| `render-currency:<name>` | FAILs when a copy is missing or differs; fix: `adlc agents render --harness copilot` |

Both checks SKIP without the binary. Both report the `deny_under_allow` shapes, recomputed
against the REQ-664 result file: a hand-set `pass` with no matching result reads
`unverified`. Schema version 2 adds four optional fields: `paths.<surface>.also` (a further
file on a surface, with its own format), `hook_output` (a hook whose output a harness
takes only as JSON), `fidelity_notes` (sentences the report prints) and
`doctor_rows[].fact` (a row reported under `harness:<name>`, never judged).

**Write modes.** `create` (the default) keeps an existing file unless `--force`;
`merge` (JSON only) refreshes the surface's `owned_keys`, unions their lists, and
keeps every other key. `CLAUDE.md` is never rewritten: it gains one `@AGENTS.md`
line when it has none.

**`render-currency:<name>`** (one framework check, registered for every detect name)
loads the adapter, compares every user-level surface it renders with a fresh render
(for a `mounted` agents surface, the canonical `model:` stamp), and evaluates the
adapter's `doctor_rows` (`path-exists`, `marker-present`, `equals-render`) from the
data. A FAIL names a remediation to run verbatim; an absent binary SKIPs.
`adlc doctor --checks render-currency:<name>` and `adlc harness doctor` call the same
function. It does not read a consumer's project layer: `consumer-sync` does, machine-wide.

**Per-harness tier columns.** `agents.harness.<name>.classes` / `.overrides` sit
beside `agents.classes` / `.overrides`; H's override > H's class > default override
> default class > shipped default, then the adapter's `tier_map` (`unverified`
omits `model:` with one stderr notice). An unknown sub-key under `agents:` is an
error. A `mounted` agents surface (Claude's) is the in-place stamp and resolves
through the default column, so a `claude` column, present or absent, changes nothing.

<!-- declared-residuals -->
**Declared residuals (REQ-657 BR-18).** Allowlist and prefix-deny matching cannot be made a gate, and the adapter framework does not pretend it can. `allowlist-fidelity` closes spellings, not this list:

- Allowlist matching is spelling-level. The lint evaluates a closed set of spellings; a deny-tier command reached in any other spelling is not seen.
- Allows that execute their arguments (`find -exec`, `awk`, `sed e`, `npx`, `npm run` / `npm exec`, `git rebase --exec`, `git fetch --upload-pack`) and `gh api` can reach a deny-tier command in a spelling the deny does not match.
- Semantic equivalents of a deny-tier command (`git restore`, `git checkout -f`, `git worktree remove --force`, `gcloud` deploys, `npm publish`) are outside the deny tier.
- This is the same exposure Claude's template has today (Rule A grandfathers it); no adapter makes it worse, and none claims to close it.
- The allowlist is never the gate (Rule B). The orchestrator's structural gates (REQ-659) are.
<!-- /declared-residuals -->

## The exec adapter contract (REQ-659, REQ-662)

A harness joins `/sprint --exec` by adding an `exec` block to its adapter. `harness_adapter.py`
validates it when `exec_schema_version` is present, and `exec_adapter.py` is the engine's view
of it. Nothing branches on a harness name: every difference between harnesses is a key here.
Which adapters carry a block, and the value each declares, are in `harness/*.yml`, and
`adlc harness doctor` prints `exec: verified` or `exec: unverified (<probe ids>)` for each
installed harness that has one. An adapter whose `exec` is the placeholder
`{flags: unverified}` has no `exec_schema_version`, so the loader leaves it opaque and the
engine refuses it by name, naming REQ-662, which adds one harness per stage.

**Schema 2 (REQ-662 ADR-1).** `exec_schema_version` is 2. The loader refuses version 1, REQ-659's
shape, and any other version, and refuses the whole adapter on an unknown key, a missing
required key or a wrong type, never half-reading it. Schema 2 keeps schema 1's keys, reshapes
three (`working_copy`, `resume`, `output`) and adds the ExecBlock's. Keys one render form reads
are required on that form and refused on any other, so a block carries no field the engine
never reads: `allow_flag`, `shell_rule` and `settings_keys` (and optionally
`shell_rule_exact`) with `allow_render: flags`; `shell_rule` and `settings_keys` (and optionally
`shell_rule_exact` and `settings_values`) with `allow_render: settings`; `rule_file` with
`allow_render: file`; and `deny_flag` with `deny_render: flags`. `settings` is a pair: the
loader refuses it on one tier without the other (REQ-662 ADR-22).

| Key | Meaning |
|---|---|
| `harness_version`, `verification`, `status`, `probes` | the harness version the block was written against; `probes` (the REQ-664 result file decides) or `recorded` (a block that predates the probe gate and stands on REQ-659's recorded evidence); the cached BR-11 verdict; and, under `probes`, one `{id, ran_at, harness_version, status}` row per required probe, copied from `.adlc/research/harness-probes/<name>.json`. `status` and `probes` are caches: `exec_verify` recomputes the verdict (below) |
| `working_copy` | `{strategy: worktree \| clone \| orchestrator-git}`. `worktree` needs the top-level `sandbox_can_reach_common_gitdir: true`, and `exec_verify` binds it to `git-write-worktree`. Only `worktree` runs today: the other two are pre-flight refusals until an adapter ships one |
| `sandbox_write`, `exits` | REQ-726, read only where `capabilities.unmatched_default` is `sandbox`. `sandbox_write` is `{mechanism: writable-roots, roots, probe}`: the path templates (`{admin}/…`, `{common}/…`, `{branch}`) a commit of the working copy writes, which the loader refuses when one names the whole directory, `..`, another placeholder, or a path BR-5 never makes writable (`config`, `hooks`, `info`, `commondir`, `gitdir`, `config.worktree`, `packed-refs`, `worktrees`), and the probe row it stands on, `git-write-worktree/sandboxed-commit`, cited in `probes` reading `pass` at `harness_version`. `exits` is `[{command, reason}]`: routine-tier commands of `templates/permissions.yml` that leave the sandbox under an allow, each with `reason` `network` or `write-outside`. Where `git add` and `git commit` are not both exits and `sandbox_write` is declared, `exec_verify` binds `worktree` to the `sandboxed-commit` variant alone; otherwise to `root-is-worktree` |
| `trust_grant` | What the **engine** does per run: `none`, `flag`, `user-config-entry`, `trusted-folders-file`. Not the top-level `trust`, which is what the harness reads. `none` and `user-config-entry` (through `exec_trust.py`) run; the other two refuse at pre-flight until an adapter ships one. `user-config-entry` appends a TOML `[projects."<path>"]` table to `paths.config.user`, so the loader refuses it when that user config's format (`formats.config`) is not one the registry marks `trust_entry`, and the grant refuses at launch when there is no user config |
| `launch`, `resume` | argv templates after the binary, each placeholder one whole token: `{worktree}`, `{last_message}`, `{session_id}`, `{settings}`, `{branch}`. `resume` must hold `{session_id}`. A block without `resume` cannot resume, and the halt says so before approval is asked for. A block without `add_dir_flag` resumes its close-out with no second directory: the engine copies the primary's `pipeline-state.json` into the close-out working copy and carries the session's changes back as data, never its `status`, `exec` or `approval`, nor `lessons`, `harness`, `validateAttempts` or `verify` where the primary copy holds them, and a REQ spanning more than one repository is refused at the pre-flight |
| `close_out` | REQ-662 ADR-32, optional: `resume` (the default) or `launch`, how the engine starts the close-out session. Under `resume` it resumes the REQ's own session in the close-out copy from the `resume` template, and a run with no session id, or a block with no `resume`, cannot go past the merge. Under `launch`, for a harness whose resume runs in the launch's working copy, it is a fresh launch from the `launch` template with the close-out copy as its process directory and the same render, write roots and state-file carry: no session id or `resume` template is needed, the halt reads `resume: ok`, its transcript and version are read as a launch's, and a close-out launch whose output names no session fails the close-out. The close-out prompt is the same either way |
| `prompt_delivery`, `prompt_flag`, `prompt_variant` | `stdin`, always. `prompt_flag` is the token run that makes a launch `stdin-prompt`'s `with-prompt-flag` variant, and the loader holds `prompt_variant` to whether `launch` carries it |
| `context_delivery` | `hooks`: the engine relies on the harness's session-start hooks. `prompt`: it relies on none, ETHOS is in the prompt, the hook file is a surface rendered absent, and BR-11 needs only `trust-then-headless`'s `allowlist-loaded` half |
| `allow_render`, `deny_render` | how the two tiers travel: `flags` on the argv; `file`, a rule file in the working copy (`rule_file`) and, for the deny tier, the user policy file too; or `settings` (REQ-662 ADR-22), both tiers in one settings document the engine writes whole in the run directory before every launch, relaunch and close-out launch, `settings_values` first and then each tier at its `settings_keys` path, which the argv names only through `config_isolation`'s `{settings}` token. `settings` on one tier needs it on the other, and nothing is written in the working copy or at user level. `deny_render` may be `none`; `flags`, `file` and `settings` need `capabilities.deny: yes`. `antigravity` declares `settings` |
| `allow_flag`, `deny_flag`, `add_dir_flag`, `shell_rule`, `shell_rule_exact`, `settings_keys` | the `flags` form: how the two tiers reach the argv. `settings_keys` may be `{}` for a harness with no settings document (REQ-662 ADR-13), and then no template may hold `{settings}`. Under the `settings` form, `shell_rule` (and `shell_rule_exact`) spell each rule, and `settings_keys` names where in the document each tier goes, `{allow: [...], deny: [...]}`, each a non-empty key path, neither inside the other; `config_isolation` must then hold `{settings}` as one whole token |
| `settings_values` | REQ-662 ADR-32, optional and read only under `allow_render: settings`: a non-empty map of top-level keys to `true`, `false`, an integer or a plain string, which the engine writes into its settings document before the tiers, `true` and `false` as JSON booleans and an integer as a number. The YAML subset keeps null, a float and a capitalised boolean as strings, so the loader refuses a value a YAML reader would take for one (`null`, `~`, `True`, `0.5`, `1e3`, `+3`, `.inf`), naming the key; a quoted integer is a string and loads. It refuses a list or map value, a key that is the first segment of a `settings_keys` path or `hooks`, so it carries no rule and no hook, and a key that `bypass_config_keys` does not list by name for a user file, so every value the engine pins for a session is one the bypass scan refuses at user level: a pin, never a widening. A path-keyed map there (ADR-18) pins nothing. The exec-render fidelity report and the census do not read it |
| `rule_file`, `user_policy_file` | the `file` form: the working-copy rule file, rendered for each run, and the toolkit-owned user-level deny file (`$HOME/...`), or `none`. The user file holds the deny tier only, never an allow |
| `allow_tools` | the non-shell tools that touch no file. A bare file tool (`Read`, `Write`, `Edit`, `Glob`, `Grep`, `MultiEdit`, `NotebookEdit`) is refused by the loader, because a bare name admits every path (BUG-265) |
| `file_rules` | the file tools, as rules with a `{root}` in each: `write` rules per write root (every repo's working copy, plus a close-out's `--add-dir`), `read` rules per read root (ToolkitRoot). A root is a plain absolute path, emitted under its given and its real spelling, because Claude matches a rule against the path as written (BUG-265) |
| `allow_extra`, `allow_extra_exact` | routine spellings the exec-scope render cannot give, `{branch}` substituted in both. Each is vetted like an operator's `sprint.exec.allow_extra`: no token that runs its arguments, nothing that wraps a deny, and no prefix entry that shares a command base with a deny (`git push`, `git branch`, `rm`): those go in `allow_extra_exact` (BUG-260). Both stay empty under `matcher: none`, where nothing can vet them |
| `engine_deny` | denies that belong to this engine, never in `templates/permissions.yml`: among them the orchestrator's own verbs, `approve` included, so the model cannot clear the gate itself |
| `forbidden_flags`, `operator_flags` | the engine-wide vocabulary plus the harness's own bypass flags, a lint backstop (`exec-no-bypass`) to the closed-world argv check; and the flag names an operator's `--harness-flag` may add |
| `exit_codes`, `output`, `denied_stderr` | raw code to `ok`, `denied`, `timeout`, `error`, an unmapped code being `error` with the code kept. `output` is `{format: json \| jsonl-stream, source: stdout \| file, final_message, session_id}`, plus `terminal_event`, required under `jsonl-stream` and refused under `json`: a truncated stream, a line that is not JSON or an empty final message is `error` with the parser's message in `notes`. The optional `failed_event` (`jsonl-stream` only) names the event a stream ends with when the harness ended the turn itself, and `error_message` where the harness's own message is: such a stream is whole, its result `is_error`, and the run is blocked, or the close-out failed, quoting that message (BUG-305, BUG-309). A run with no terminal claim is `denied` on the result's denial list or on a stderr line matching `denied_stderr`, read from the harness's own output and never from the model's text. A run that claims `blocked` or `failed` after such a refusal keeps its terminal and gains a dashboard note quoting what the harness recorded (BUG-290). A line over 300 characters is cut in the middle, keeping what the pattern matched. The optional `sandboxed` (`jsonl-stream` only) is `{event, key}`: the harness's own tool record and the object in it whose `sandboxApplied` says a call ran in the harness's sandbox (REQ-662 ADR-14, ADR-21), read only there, so a model-written argument holding the key counts for nothing; a block without it reads the key under any `toolTelemetry` object. The optional `status` (`json` only, REQ-662 ADR-23) is `{key, ok}`, both required: the key path of the harness's own outcome in the result object and the value it holds on success. Any other value there, or none, is a parse failure, `the harness reported status <value>, not <ok>`, so exit `0` alone is not `ok`; `error_message` keeps the harness's own words beside it. `antigravity` declares `{key: status, ok: SUCCESS}` |
| `session_record` | REQ-738, optional: where the harness files each session's record and which field of its first line names the version of the process that created the session: `{root, dirs, name, record_type, id_key, version_key, reported_as}`, all required. `root` is a `$HOME/…` path with no `..` and no other variable; `dirs` a `strftime` pattern of `%Y`, `%m`, `%d` and `/`, or empty when the records sit under `root` itself; `name` holds `{session_id}` once, at most one `*` and at most one `/`, and otherwise letters, digits, `.`, `_` and `-`. A `/` stands only after a per-session directory whose name holds `{session_id}` (REQ-662 ADR-12: `{session_id}/events.jsonl`), and the record is looked for only in such a directory, one not linked out of `root`; `id_key` and `version_key` are dotted key paths; `reported_as` holds `{version}` once and formats the record's version as `<binary> --version` prints it. `codex` and `copilot` declare it. `format: log-lines` (REQ-662 ADR-25) is the second form, for a harness that writes a log per launch and names no version in any session record: `{root, dirs, name, format, id_lines, version_line, reported_as}` and the optional `line_header`, with `record_type`, `id_key` and `version_key` refused. `dirs` is empty and the logs sit under `root` itself; `name` holds one `*` and no `{session_id}`; `id_lines` is a non-empty list of line prefixes, each holding `{session_id}`, that name the session (a launch's and a resume's); `version_line` is the prefix of the one line whose remainder is the version; `line_header` `glog` reads a line only behind a glog header (`I1209 05:15:29.069695 40 server.go:3178] `) and from after it, `none`, the default, from its start. The record is the one log modified at or after the launch's start holding an `id_lines` line, bound as a transcript record is, with exactly one `version_line` line; where more than one names the session, a log whose first glog line is timed before the start is not the launch's. `antigravity` declares `log-lines`, reading `agy`'s `cli-*.log`. An adapter without it launches and is judged as before |
| `env_passthrough`, `auth_env` | the only variables a child inherits, beside the ones the engine sets (`ADLC_EXEC_RUN`, `ADLC_EXEC_RUN_TAG`, the child's forge credentials) |
| `child_token_login` | REQ-662 ADR-21, optional: `{refused_prefixes, refused, accepted}`, every key required, for a harness that takes the child's `GH_TOKEN` as its own login. `refused_prefixes` is a non-empty list of non-empty strings, `refused` names that kind of token and `accepted` what the harness takes instead. Without `--shared-credentials`, the pre-flight refuses a scoped child token that starts with one of the prefixes, naming the variable, `refused`, the prefix and `accepted`, never the token. Copilot declares `[ghp_]`: a classic personal access token fails every launch at authentication. Absent, no token is checked |
| `env_set`, `forbidden_env` | REQ-662 ADR-12. `env_set` is a map of variable to literal string value that the child's environment carries beyond the passthrough, set after the passthrough copy and before the engine's own variables; a name matches `^[A-Z][A-Z0-9_]*$`, never starts `ADLC_` (the engine's prefix), is never another variable the engine sets in the child (`harness_adapter.ENGINE_ENV`, the one list the loader and `child_env` read: `GH_TOKEN`, `GH_CONFIG_DIR`, `GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_<n>`, `GIT_CONFIG_VALUE_<n>`), and is never also in `env_passthrough` or `auth_env`, and a value is a string. `forbidden_env` lists the variables that bypass or redirect the adapter's rules: the loader refuses any of them in `env_passthrough`, `auth_env`, `env_set` or the top-level `version_lookup.env` |
| `fence_runner_env` | REQ-662 ADR-14: `refused` (the default) or `admitted`, a declaration that the harness runs the fence runner with an environment the model set. The loader refuses `admitted` where `capabilities.unmatched_default` is `sandbox`, because there the runner's allow is the exit from the sandbox. Under `admitted`, a tool record whose `toolTelemetry` holds `sandboxApplied: "true"` blocks the run, or fails its close-out, as a Rule B protocol violation: the declaration holds only while the harness runs unsandboxed |
| `trust_watch` | REQ-662 ADR-15: `{path, format, key}`, required under `trust_grant: flag` and refused under any other grant. The user config the harness could record trust in: `path` absolute or `$HOME/…` with no `..`, `format` `json-comments` (strict JSON after whole-line `//` comments), `key` the dotted key path of the trust list. The grant and the revoke write nothing; the engine snapshots the sorted entries at `key` before the grant and compares them once the harness is gone: an entry added logs `trust_file_changed` naming it, a change elsewhere in the file logs nothing, and a file that does not read logs `unreadable` in place of its snapshot, never read as empty. None of it refuses |
| `denial_continues` | REQ-662 ADR-16: `true` for a harness that carries on after a denial, `false` by default. Under `jsonl-stream`, `output.denials` may then carry `match`, a non-empty list of substrings: a record of that event whose value at `key` holds one is a denial. Beside `match`, `command: {event, key, join}` says where the denied command is: in the denial's own record, or, with `join` (required when `command.event` is another event), in the latest record of `command.event` at or before it whose value at `join` equals the denial's. On such a block every matching record is a denial, which reads `denied` whatever the session claims. A stream cut short, or with an empty final message, reads `error`, and a denial in it still blocks (REQ-662 ADR-21): the engine reads the denials from the harness's records, never from the exit class, and the parser's message stays in `notes`. The run is blocked, or its close-out failed, with the denied commands and the last message in its blockers. The loader refuses `true` unless `output.format` is `jsonl-stream` and `output.denials` carries `match`, since without the collector no denial would be read. `match` and `command` are refused under `json` and on any other output field |
| `denial_transcript` | REQ-662 ADR-24, optional: where a harness that prints no denial records one in its session transcript: `{root, dir, name, prompt, end, denial, command}`, every key required. The engine reads the transcript of the launch's own session id, bound to the prompt it sent, and a run whose transcript records a denial is `denied`; a transcript it cannot find or read blocks the run. It needs `denial_continues: true`, where it stands in for the `jsonl-stream` collector: the loader refuses it beside an absent or `false` `denial_continues`, naming both keys, because there a session's claim outranks a denial and the denials it collects would be recorded and ignored |
| `usage_transcript` | REQ-742 ADR-6, optional: where the session transcript the session's own token usage is read from lives, and which records carry it: `{root, dir, name, record, id, timestamp, usage, fields}`, every key required. `name` holds `{session_id}` exactly once, so the transcript is the launch's own session's, bound as `denial_transcript` binds; `dir` is one directory level below `root`. After the harness exits, `usage_record.py` counts each message id once (its last record), sums the declared `fields` as the record's tokens, and attributes each record to the phase whose interval (`run_outcome.phase_intervals`) holds its time; the engine writes one `session` entry per phase to `agentUsage` at every terminal (`record-agent-usage --replace session`). A transcript it cannot bind or read writes nothing and logs one `usage_record_read` line: usage is telemetry and never changes the run's outcome. Subagent transcripts are not read |
| `config_surfaces`, `bypass_config_keys`, `rules_reload` | every working-copy path the harness reads once trusted, each rendered whole or absent; the keys, per config file, that relax approval or sandboxing (a `.json` file is read as `json-comments`, `exec_trust.read_json_comments`: whole-line `//` comments dropped, then strict JSON, and one that does not read refuses naming the file and what to remove); and whether the harness re-reads a rule file mid-run (`startup`, `live`, or `unknown`, read as `live`). A file's bypass list is all dotted-key strings, or exactly one path-keyed map `{map, entry, covers}` (REQ-662 ADR-18): `map` names the file's map keyed by paths, never split on dots, `entry` the key under each path whose non-empty value is an allow from outside the argv, and `covers` `ancestor` or `exact`. A list mixing the two forms, or holding two maps, is refused naming the file. A map's locations are compared resolved, never split on dots, with each working copy, each main repository root and the close-out's working copy |
| `bypass_config_dirs` | REQ-662 ADR-21, optional: a map from a user directory (`$HOME/…` or `$ADLC_HOME/…`, no `..`, never the bare prefix) to a non-empty list of glob patterns relative to it (letters, digits, `_.-/`, `*?[]!`, no leading `/` and no `..` segment): the folders whose files the harness loads in every repository, outside the argv and every working copy. Before every launch and resume the bypass scan walks each, and an entry at any depth whose path below the folder matches a pattern, compared without case (`*` crosses `/`), refuses the run naming the file. An absent or empty folder passes, and one the engine cannot list refuses. The folder may be a link, and is followed; no link below it is followed, and a link there to a folder that matches no pattern refuses. The walk lists at most `exec_surfaces.DIR_WALK_DEPTH` folders deep and reads at most `DIR_WALK_ENTRIES` entries, and a deeper folder or a longer walk refuses rather than read part; it stops at the `DIR_HITS_MAX`th match. Copilot declares `$HOME/.copilot/hooks` (`*.json`) and `$HOME/.copilot/extensions` (`*/extension.mjs`, `*/extension.cjs`, `*/extension.js`). A working-copy directory is a config surface instead |
| `bypass_config_files` | REQ-662 ADR-32, optional: a non-empty list of user files (`$HOME/…` or `$ADLC_HOME/…`, no `..`, never the bare prefix and no trailing `/`), each listed once, whose presence alone refuses the run. At the pre-flight and before every launch, relaunch and close-out the bypass scan `lstat`s each, and one that is present refuses, naming the path: a link counts, a dangling one included, nothing in the file is read, and the keys `bypass_config_keys` lists for it are not scanned. An absent path, or one under a component that is not a directory, passes; one whose presence cannot be told refuses. Antigravity declares `$HOME/.gemini/antigravity-cli/settings.json`, which `agy` rewrites during a launch: an operator who keeps one moves it aside for an exec run. No other shipped adapter declares it, and a working-copy file is a config surface instead |
| `shell_timeout_s` | `{value, verified, delegate}`. `delegate: supported` needs a verified value of at least 120 s; otherwise the engine sets `ADLC_DISABLE_DELEGATE=1` in the child |
| `matcher` | `claude`, whose statement matching `exec_matcher` models, or `none`, on which no fence routes `direct` |
| `config_isolation`, `config_isolation_help`, `sandbox_refuse`, `residuals`, `trust_notice` | how a `flags` harness's resumed close-out ignores working-copy config, or, under the `settings` form, the tokens that name the engine's settings document on every launch (`[--settings, "{settings}"]` on `antigravity`), and the flag names looked for in `<binary> --help`, which the pre-flight refuses a binary without; a setting that refuses at pre-flight; and what the two tiers do not stop, stated |
| `fence_runner` | the toolkit-relative path of the fence runner (REQ-682), `tools/adlc/fence-run`. `tiers()` resolves it once under ToolkitRoot and spells it in the adapter's allow form (a `Bash(<root>/<fence_runner>:*)` flag under `allow_render: flags`, a prefix rule in the rule file under `file`), refusing the launch unless the path is absolute, plain (`^/[A-Za-z0-9_./-]+$`, because a quoted path does not match a prefix rule), a regular file and still under the root after `realpath`. With it set, the exec render carries no fence rule and reports `fence.partial-source` as `inexpressible` (runner), and `capabilities.fence_broad_spelling` is not required. Under `fence_runner_launcher: temp` the allow names the run's launcher in its place (next row) |
| `fence_runner_launcher` | `none` (the default) or `temp` (copilot-exec-manual.md fact 3): what a session calls the fence runner by. Under `none`, the runner's own path under ToolkitRoot. Under `temp`, for a harness that lets a command touch only its working directory and the system temp directory (Copilot CLI 1.0.119, which refused the runner under its own allow), a launcher: the engine picks one path per run when it prepares it, `<temp>/adlc-fence-<32 hex>/fence-run`, `<temp>` being the real path of the child environment's `TMPDIR` when that names a directory, else `/tmp`, and the run record keeps it as `runnerLauncher`. Before each launch, relaunch, resume and close-out launch, beside the launch record, it writes the file whole, mode 0700 in a folder of mode 0700 that must be this user's and not a link, renamed into place so nothing there is followed, and refuses the launch if the folder is not directly under the child's temp directory then; it removes the folder wherever it removes the launch record. The launcher sets `ADLC_FENCE_RUNNER` to its own path and execs the runner `fence_runner` resolves, vetted again at each write, by its absolute path, its arguments unchanged. `tiers()` and `rule_files()` take the launcher as the runner's allow, every runner line of the prompts names it, and `fence-run show` names it too when called through it (it reads `ADLC_FENCE_RUNNER`, which chooses words only). Without a launcher `tiers()` names the runner itself: the pre-flight's render and the census, which `fence-run` recomputes, read that. The loader refuses `temp` where `capabilities.unmatched_default` is `sandbox`, whose sandbox writes the temp directory. A declared residual: the launcher sits in a directory the session can write (`write` is unscoped on Copilot), so a session can rewrite it mid-launch, as it can already run any command through the routine `awk` (REQ-662 ADR-14); each launch and resume writes it whole again |

**`version_lookup` (top level, REQ-662 ADR-12).** `{argv, env}`: the tokens after the binary
that print its version, and the variables set for that one call (`env_set`'s name rules),
default `{argv: [--version], env: {}}`. It sits beside `binary`, not under `exec`, because the
detect and doctor rows read the version too. `harness_adapter.version_lookup`,
`fence_runner_env`, `fence_runner_launcher` and `denial_continues` give each key's value with its
default. `bypass_config_dirs`, `bypass_config_files` and `child_token_login` have no
accessor: each is read from the block where it is used, and absent means no folder is scanned,
no file refuses by its presence and no child token is checked.
`output.sandboxed` is read under `output.format: jsonl-stream` only, and the loader refuses it
under `json`.
`harness._version` runs the lookup for every reader: `adlc harness detect` (the shipped adapter
of the name), the doctor rows, `exec_verify.installed_version` and the exec gate.

**The modules REQ-662 adds.**

- **`exec_verify.py` (BR-11, ADR-2).** `verdict(adapter, result, installed_version)` is the one
  answer to whether an adapter may launch. It reads `verified` when every hard probe reads
  `pass`, every declaration-bound probe reads `pass` or `fail` and agrees with what the block
  declares, and the result's version, `exec.harness_version` and the installed binary's
  version are equal. The result is read from
  `<ToolkitRoot>/.adlc/research/harness-probes/<name>.json` only, never from a working copy,
  and a missing file reads `unverified`. The engine calls it at launch, before a relaunch, at
  the close-out and in `approve` before the merge; `adlc harness doctor` prints `exec:
  verified` or `exec: unverified (<probe ids>)` from the same call. `verification: recorded`
  skips the gate.
- **`exec_trust.py` (BR-5, ADR-5).** For `user-config-entry`: one commented block,
  `[projects."<working copy>"] trust_level = "trusted"`, appended to the adapter's
  `paths.config.user` before a launch and removed byte for byte when the harness exits. The path
  must be absolute and under the run's working-copy root, or nothing is written. An entry
  already there is `pre_existing` and survives; a block already gone is a warning. Writes are
  serialized by a `mkdir` lock beside the file, a grant refuses while REQ-664's probe
  recovery marker exists, and no write touches `hooks.state`. A grant reads the file with the
  bypass scan's reader (next item), and a file that reader refuses is refused before a byte is
  written, with the construct name and action the scan gives. A copy of the block inside a
  multi-line string or array is the operator's text: the grant does not count it and the
  revoke never removes it.
- **`denial_record.py` (ADR-24).** The denials a harness records only in its session
  transcript, for a block that declares `exec.denial_transcript`. After the harness has exited
  and been reaped, it reads the transcript of the session id the launch's own stdout reported,
  under `root/<dir>`, the chunks matching `name` in name order as one stream, each bound as
  `session_record.open_bound` binds a record, the newest written at or after the launch's
  start. The launch's turn starts at the first `prompt` record holding, as a whole line, the
  first line of the prompt the engine sent, its send tag (for a resume, the last such record) and must end on an `end` record. A
  later record matching `denial` whose text holds one of `denial.match` is a denial, its command
  each `command.arg` of a `command.name` call in the record before it, cut to `DENIAL_TEXT_MAX`. It reads lines, never the
  whole file, up to 16 MiB a line and 1 GiB a stream, waits 5 s for a transcript not yet whole,
  and otherwise reads `unread`, which blocks the run (`denial_record_unread`) or fails the
  close-out: a denial it cannot rule out. It never writes, moves or deletes a file, and never
  imports `harness_probe`.
- **`exec_surfaces.py` (BR-4, BR-15, BR-16, ADR-4).** Everything the engine writes for a run
  outside its run directory. Each `config_surfaces` entry is rendered whole or absent, and a
  stray file in a directory surface is deleted. Every path component is `lstat`ed: a
  symlink, a hardlink or a non-regular file refuses. One sha256 manifest is checked before
  launch and before resume, where a mismatch is repaired and logged
  `rule_file_rerendered`, and when the harness exits, where it is a
  `config_surface_violation` that blocks the run. It runs the `bypass_config_keys` scan. A TOML
  config is read by `toml_merge.scan`, the reader the trust grant and the renderer's merge, list
  union and drift check use too. It follows a multi-line array or string to its end, and a
  `bypass_config_keys` key written as one refuses the run as that key, naming its lines and
  never its text. A top-level inline table, a top-level dotted key, `[[array-of-tables]]`, an
  inline table that spans lines, a string or array never closed, a duplicate key or header, an
  escaped key, a BOM, a carriage return and any other line that is not `key = value`, a
  `[table]` header, a comment or blank refuse the run, with a message naming the construct, its
  line (or the whole file) and what to write instead. It writes the user policy file whole
  and atomically under a lock, checking its folder against the engine's record at launch and
  resume. The halt-time exec-path gate is `exec_gates.check_exec_path`: a PR touching a
  rendered path or a surface refuses `approve`, and `--ack-gate-change` does not reach it.

| Command | Does |
|---|---|
| `adlc harness install --exec --harness <name>` | writes the adapter's `exec.user_policy_file` whole and atomically under the lock, and records its folder; a run's pre-flight writes it too when it was never installed. The file is user-level, so it persists across runs and projects and applies to the operator's own sessions |
| `adlc harness render --harness <name> --scope exec` | prints the structured exec-scope entries and the fidelity findings; writes nothing |
| `adlc sprint-exec run --harness <name> [--allow-unverified] <REQ>...` | launches. `--allow-unverified` launches an adapter the verdict reads `unverified`, with a loud line on every launch, and the ledger records it. It is read from the command line only, applies only to the launches of the invocation that received it, never covers `approve`, and bypasses nothing else |

**The fence runner (REQ-682).** No allow admits a fence that sources a partial: Claude refuses `.`
and `source` whatever the allow says, and judges a compound command one statement at a time
(`exec_matcher.py` holds the measured rules). So an exec model runs toolkit fences through one
executable:

- `fence-run run <id> [--arg NAME=VALUE]... [--arg-file NAME=PATH]...` runs the census fence
  `<id>` (`<toolkit-relative path>#<ordinal>:<sha8>`). It recomputes the census
  (`fence_census.py`) from its own real path on every call, so it trusts no cache, manifest or
  environment variable. It refuses an id whose fence changed or whose route is `direct`,
  `engine` or `excised`, checks each value against its placeholder's full-match pattern, binds it
  as an `ADLC_ARG_*` variable expanded once inside double quotes, and runs the fence under
  `/bin/sh` after sourcing `adlc-home.sh` and `forge.sh` from the install, with
  `ADLC_FENCE_TOOLKIT_ONLY=1` set last, so no partial takes a working-copy arm.
- `fence-run show <file>` prints a file of the exec set with each fence in its route's form: a
  runner call, the fence unchanged (`direct`), or one line naming why it does not run. A
  runner call single-quotes its id: Codex matches no prefix rule against a command holding a
  bare `#`, so a bare id ran the runner inside the sandbox (measured on codex-cli 0.166.0,
  2026-11-18). Called through a run's launcher (below), each runner call names the launcher,
  from the `ADLC_FENCE_RUNNER` it sets; that variable chooses words and nothing that runs.
- **Its launcher (copilot-exec-manual.md fact 3).** On an adapter declaring
  `fence_runner_launcher: temp` (Copilot) a session never names the runner's own path: headless,
  Copilot CLI 1.0.119 refuses a command naming a path outside the working directory and the
  system temp directory, its allow rule notwithstanding. The engine writes
  `<temp>/adlc-fence-<32 hex>/fence-run` before each launch and resume, a `/bin/sh` file that
  execs this runner by its absolute path with its arguments unchanged, and removes it as each
  launch ends; the allow, the prompts and `show` name it (the adapter contract's
  `fence_runner_launcher` row). The runner then reads the toolkit and the census from its own
  real path, as before. A declared residual: the launcher's folder is one a Copilot session can
  write, so a session can rewrite the launcher mid-launch, and its next runner call then runs
  what the session wrote. That reaches nothing the routine tier's `awk` does not already reach
  on Copilot (REQ-662 ADR-14), and each launch and resume writes the launcher whole again.
- Exit codes: a fence's own status is passed through; **3** is the runner's refusal, always one
  stderr line `opaque_entry_refused: <id>: <reason>`, with nothing run. Three more statuses
  mean nothing ran and the caller can put it right (BUG-287, REQ-719). **65**, with one
  `fence_run_bad_value:` line, is a value to correct: a value of the wrong shape (a relative
  path where the fence takes an absolute one, an `--arg-file` outside the working copy, a name
  the fence does not take), or a PR number that is not the caller's PR (below). **69**, with
  one `fence_run_sandboxed:` line, is a call that cannot write the home directory, which on
  Codex means it was chained after a command with no allow and the whole line ran inside the
  sandbox: run it again as a command of its own. The check reads no git state, so it answers
  the same wherever the git directory is; under an exec run a home it cannot read (unset, not
  absolute, not a directory) is 69 too (REQ-726 ADR-5). **75**, with one `fence_run_unverified:` line, is a PR
  number the runner could not check because the forge could not be read: run the same line
  once more, then report it as a blocker. The three numbers sit above what a fence's own
  commands return, and the stderr line is what names the case.
- **The PR tie (REQ-719 ADR-3).** A value bound to a placeholder whose value is a PR number
  (`prNumber`, which carries the PR mark in `fence_census`'s closed tables) must be the
  caller's PR: the open, same-repository PR whose head is the branch checked out where the
  runner was called. After the value checks and the sandbox check, and before any command of
  the fence, the runner reads each such value once, with `adlc_forge_pr_view <n> --fields
  number,state,headRefName,isCrossRepository` under the fence's own preload and environment, so
  it reads the forge repository of the calling directory and the mock forge answers it. Any
  field that differs, or `error_class=pr-not-found`, is 65, and the line names the value and
  the branch and no field of the PR it read. No branch checked out is 3, decided before any
  read. Under an exec run the branch checked out must also be the run's own branch
  (`run_branch_refusal`, the check a push fence gets): any other is 3, with an
  `opaque_entry_refused:` line, before any read. Without it a session could check out a local
  branch named after another PR's head and pass the tie for that PR. The adapter's own
  `opaque_entry_refused:` (its Azure DevOps arm under the runner) is passed through as 3. Any other error class, an answer that does not parse, or no answer in
  20 s is 75. So is a forge CLI that could not be run (the read exited 126, 127 or on a signal:
  a missing `gh` is not a wrong number), and a branch git could not name for a reason other
  than a detached `HEAD`. The branch check rests on `ADLC_EXEC_RUN` being set for the call, as
  the push rule does (REQ-662): with it unset the tie holds the checked-out branch only. A tied fence's census record names its values under `tied`, and its reach
  includes the read. One tied CI call, Phase 7's, therefore lasts at most its wait (`ciWait`
  admits 0 to 60 seconds), the read (at most 20 s) and one forge read.
  The routing rule is a closed set of shapes (BR-13). The fence text is the toolkit's, so this
  is a check on its authors, and it does not trace where a value came from: a runner fence
  does not route, and `fence_census.py --check` fails naming the operation and the word,
  unless every call of an `adlc_forge_pr_*` operation but `pr_create` and `pr_list` is its one
  PR argument first, then literal options, the one-word values of the options the adapter's
  own parser consumes a value for, and redirections. The PR argument is a marked placeholder
  alone in its word (`'<prNumber>'`), a marked variable alone and double-quoted
  (`"$prNumber"`), or `"$n"` where `n` is set exactly once in the fence, by an assignment
  whose whole value is one `$(adlc_forge_pr_create …)` or `$(adlc_forge_pr_list …)` with
  literal arguments (BR-14). Any other word is refused: an unmarked placeholder, a variable of
  any other origin, a positional parameter, an unquoted or mixed expansion, a second
  positional. A call with no PR argument is refused too: `gh` would then take the PR of the
  branch's own configuration, which the session writes. Refused as well, in a fence with a PR
  operation: `-R`/`--repo` in any spelling (the tie's read is made without it); an assignment
  to a `GH_*`, `GIT_*`, `ADLC_FORGE_*` name, `HOME`, `XDG_CONFIG_HOME` or `PATH`; a `cd`; an
  `ADLC_ARG_*` name written in the fence; a function, an alias, `unalias`, `unset -f`, `hash`
  or `enable` (the adapter runs `gh`, `printf` and more by name); a process substitution; and
  a PR operation passed to another command, run from a nested shell or a string, or named by
  a variable, instead of being a command the check reads. At run time the runner marks every
  bound `ADLC_ARG_*` readonly before the fence's body, and gives the fence `/dev/null` as stdin.
  **No fence is exempt (BUG-288).** `/architect`'s footprint fence (`architect/SKILL.md`)
  took its PR number from `pipeline-state.json`, which the session writes, and was the one
  fence a table, `DECLARED_UNTIED`, let route untied. It now takes the number as the marked
  `"$prNumber"` and publishes one repo's footprint per call, so the runner's read covers it
  and its census record carries `tied`. The table and the `untied` key are gone, and
  `fence_census.plan` takes no fence id: a PR operation whose argument is not a closed shape
  does not route, whichever fence holds it. The state file's number is only compared with the
  bound value, and a difference ends the fence with status 2 before any forge call.
  **The tie trusts the caller's forge selection.** The read runs in the fence's own
  environment, so `GH_REPO`, `ADLC_FORGE_REPO`, `ADLC_FORGE_PROVIDER_OVERRIDE` and the
  `ADLC_FORGE_MOCK*` variables are the caller's: a session that sets one of them for the
  runner chooses which forge answers the tie, and the fence's own forge calls go to the same
  place (the README's declared residuals).
- **`--arg-file`** is opened from a handle on the working directory, one path component at a
  time, following no symlink at any component, the last included. The path is relative with
  no `..` segment, or absolute under the working directory in its given spelling (`$PWD`) or
  its real one (`/var` and `/private/var` on macOS); the file's own path is never resolved.
  The regular-file check, the 1 MiB cap and the UTF-8 check are made on the opened
  descriptor, and the text is read from it. A FIFO or a device is refused without blocking.
  Every failure is 65. A symlink inside the working copy that points inside it is refused too,
  and a hard link is not detected (the README's declared residuals).
- **Its git environment.** No caller `GIT_*` variable reaches a fence, so neither does a
  caller's `GIT_SSH_COMMAND`, and every git call it makes is pinned to `core.fsmonitor=false`
  and `core.hooksPath=/dev/null` through `GIT_CONFIG_COUNT`, over the repository's own config.
  Those are two of the keys the orchestrator pins for its own git calls; its ssh and credential
  pins point at its run directory and would break an operator's push credentials, so the
  runner does not take them. The rest of that config is honoured, and a model can write it, so
  the two pins are defense in depth (the README's declared residual (f)). The same variables
  also pin `sandbox_roots.MAINTENANCE_PINS` (`gc.auto=0`, `maintenance.auto=false`,
  `fetch.writeCommitGraph=false`), the one list the engine's own git and, on Codex, the
  session's carry too: a repack a fence's fetch set off would read as a change to the object
  store the engine checks around each launch (REQ-726 Phase 5).
- **The launch record (REQ-726 ADR-6).** Under an exec run, before the PR tie and again
  immediately before the fence, the runner holds the call to the record the engine wrote
  before the launch (`launch_record.py`): the calling directory's git directories, each path
  value the census confines to it, and each key of `launch_record.CONFIG_KEYS`, read again
  with `git config --show-origin` and compared with `launch_record.changed_keys`. It reads them
  with the git binary the engine read them with, the absolute path the record names
  (`launch_record.record_git`), and falls back to `git` on `PATH` only when the record names
  none or that path is not an executable regular file: another git reads its system config
  from another file. Every launch writes the first launch's entry again (BR-16), so a key
  changed after it is refused at every later fence, and the relaunch prints one
  `sprint_exec.LAUNCH_BASELINE_NOTE` line naming it.
- **Its Python.** A fence runs in the working copy, which the session writes. Every inline
  `python3 -c` helper in `partials/forge.sh` runs as `python3 -I -c` (REQ-719), so a module
  planted there, such as a `json.py`, is not imported in place of the standard library's.

**One census per adapter (REQ-662 ADR-8).** Each exec-capable adapter has its committed census,
`harness/<name>/exec-fence-census.json`: every fence, its route, its values and its reach. On
`matcher: claude` a fence may route `direct`; on `matcher: none` none does. The engine's
The census's `routes_direct` is `ExecAdapter.has_matcher`, which reads the modelled-matcher list in `harness_adapter`, so the two read one answer. The runner
accepts a fence that is `runner` in the census of any exec-capable adapter under its own root,
and the reach of every `runner` route is audited against the union of every such adapter's deny
tier and `engine_deny`, so whichever harness calls, no accepted route reaches a command any
adapter denies. `test_exec_reach.py` audits that reach statically over the function closure and
dynamically under recording stubs, and fails on any deny-tier command, so a new fence or
partial function starts refused until it is checked (BR-4). `fence_census.py --check` holds
each golden fresh.

**The branch push through the runner (REQ-662 ADR-9).** Codex's prefix rules have no exact form,
so no `git push` allow is rendered there, and a push left unmatched runs inside the sandbox,
without network. Step 0's push fence is therefore a `runner` fence on `matcher: none`, audited
as a second push kind: its argv must be exactly `git -C $ADLC_ARG_worktree push -u origin
$ADLC_ARG_branch`. At run time `worktree` must be the directory the runner was called from,
`branch` must match `^(feat|fix|chore)/[A-Za-z0-9][A-Za-z0-9._-]*$` and be the branch checked
out there, and under an exec run (`ADLC_EXEC_RUN` set to the run's REQ id) it must be that REQ's
branch. On `matcher: claude` the fence stays `direct`, under Claude's exact rule.

**Trust, for an adapter whose grant is real.** Grant before launch, per working copy, the
close-out copy included. Revoke on every exit path: merge, reject, abort, crash. Remove exactly
what the run added, and never leave an entry for a path that is gone. A `user-config-entry` or
`trusted-folders-file` grant edits a file the harness may rewrite while it runs, so re-read
before writing, replace atomically, and verify after. On Codex the grant is not what loads the
rules: `codex exec` writes a lasting trust entry for the main repository root by itself when
no entry covers its directory, and the engine's entry for the working copy is what keeps it
from doing so (`.adlc/research/harness-probes/codex-exec-manual.md`).

**What REQ-662 carried from REQ-659.** Codex's `sandbox_can_reach_common_gitdir: true` holds
because an allowed `git commit` runs outside the sandbox, while a sandboxed command stops at
`index.lock` (REQ-655). A Codex hook's review key contains the absolute path, so every working
copy starts unreviewed and `codex exec` skips the hook silently, which is why the Codex block
declares `context_delivery: prompt`. `agy -p` ends at the first tool it would need to prompt
for, with exit 0 and an empty response, and a failed run exits 3 (REQ-658, `agy` 1.4.12), which
is why `ok` with no terminal claim is `failed` for every harness. On 1.5.27 a headless `agy`
runs a command no rule names, and a deny prints nothing and exits 0 with `status: SUCCESS`, so
the `antigravity` block reads denials from the session transcript (`denial_record.py`).

**What REQ-719 adds to the engine.** `abort` has a second arm: a `blocked` run whose recorded
`exec.pid` and `exec.closeOutPid` are not live is dropped. It ends `failed`, nothing is
signalled, no forge call is made, and the branch, the PR and the working copy are left for a
person. What the engine rendered is restored, trust is revoked, any approval or answer token
is discarded, the run leaves the merge queue, and approvals held behind it are released. On
`awaiting_approval` with no live process `abort` is refused, naming `reject`. Both arms record
`exec.abortedFrom`, the status `abort` found (`running`, `stalled` or `blocked`), beside
`exec.abortedBy` and `exec.abortedAt`, and print one line naming the REQ, who aborted it, the
working copy, the branch and the PR, and, when the run was blocked after some repositories
of a cross-repo plan had merged, `; already merged: <repo ids>`, read from `mergedRepos` in
the run record, which only the engine writes. The kill arm also discards the run's tokens, takes the run out
of the merge queue and releases approvals held behind it. `abort` and `answer` are refused,
with nothing changed, while the merge worker is rebasing that run after another REQ merged:
run the command again once the worker has relaunched it or halted it again. A hold is released
once the run it waits behind is terminal, read from disk when this supervisor has not loaded
it, or has no run on disk at all, so an `abort` or `reject` made with no supervisor running
no longer leaves a later `resume` waiting. In the run-outcome log `reject` writes the terminal
`rejected` with an empty reason, which only engine `exec` may write, and `abort` writes
`failed` with the reason `aborted`. The mock forge (`forge_mock.py`) answers `pr_checks`, the
op behind `adlc_forge_pr_checks`, from a PR's `checks` list in its store, and from the
scenarios `checks-pass`, `checks-fail`, `checks-pending`, `checks-none` and
`checks-pending-then-pass`. A PR with no list reads `none`. A fixture writes that list with
`forge_mock.py set-checks`, a helper and not a forge op: like `make-head` it is not written to
`calls.log`, so a test's record of forge calls never shows it, and no scenario applies to it.

**What BUG-291 changes.** Three gaps one answered Codex launch found
(`codex-exec-manual.md`, facts 13 to 15).

- *A relaunch is not stalled by the wait before it.* Every launch records its start in
  `exec.launchedAt`; `exec.startedAt` stays the run's first start, and the dashboard row still
  shows that one. A run is `stalled` when the later of the working copy's last state write and
  `launchedAt` is older than `sprint.exec.stall_minutes`. Measured from the state file alone,
  a run answered after a 109-minute wait read `stalled` on its first poll. A run record
  written before the field existed is measured from `startedAt`. The run-outcome line's
  `elapsed_s` is unchanged: REQ-648 defines it as the pipeline's `startedAt` to the terminal,
  spanning any pause, for every engine, and no reader depends on it. Changing it for `exec`
  alone would give one field two meanings, so on an answered run it is wall-clock time and
  not the time the sessions took.
- *Git's lock error on a chained line.* The exec notes gain `exec_prompt.SANDBOXED_GIT_NOTE`,
  after the refused-line note in the pipeline prompt and in the close-out's head (since REQ-726,
  only where the run's commit is not inside the sandbox; see below): a `git add`
  or `git commit` chained after another command can run in the sandbox, where it fails with
  `index.lock` and `Operation not permitted`; that is not a blocker; the two are run again,
  each on a line of its own; a blocker is reported only if one fails that way alone. A solo
  `/proceed` does not read it, having no such sandbox. When a run ends `blocked` or `failed` on
  the session's own account and the launch's stdout log holds Git's line
  (`sprint_exec.SANDBOXED_GIT`), the run gains the note `launch <n>: the session's log holds
  Git's …`, on a harness whose adapter declares `capabilities.unmatched_default: sandbox` and
  on no other. The terminal, the exit class and the run-outcome line are unchanged, and a run
  that reaches the gate gets no note. The log is the session's own output, so the line can be
  one the model quoted: it is shown to a person and decides nothing.
- *Step 0's draft PR opens once.* The fence of `proceed/phase-0-setup.md` item 8a reads
  `adlc_forge_pr_list -R … --head … --base … --state open --json number,url --jq …` first.
  When that prints a PR, the fence prints it (`url=`, `number=`, `state=OPEN`), then
  `pr_exists=1`, and creates nothing. Anything else, an empty answer, an error or the JSON
  the Azure DevOps list prints whatever `--jq` says, goes on to `adlc_forge_pr_create` as
  before, where a real forge refuses a duplicate itself. The fence names only the two forge
  operations that take no PR, so it is untied and routes `runner` on every exec adapter; its
  reach gains `gh pr list`. `forge_mock.py` now refuses `pr_create` for a head and base that
  already have an open PR, as `error_class=pr-already-exists` with the forge's own words
  (`gh`'s, with the PR's URL on a second `raw=` line; `TF401179` under the `azure-devops`
  provider): that is the class `_adlc_forge_classify` gives those words (BUG-292; it was
  `network` until then, and still is from a vendored `forge.sh` older than the class).
  Its `pr_list` filters on `--base`, and under the `github` provider models one `--jq` program
  shape, `.[] | "<text with \(.field) and \n>"`; any other program prints the JSON document.

**What REQ-720 adds to the engine.** A blocked run is answered with a one-time token, and a
dispatch whose caller the kernel cannot name is refused
(`.adlc/specs/REQ-720-exec-answer-token/architecture.md`).

- *The answer token.* `Run.status` has an observer, installed on every run the orchestrator
  holds. A run that enters `blocked` from any other status gets a token from
  `exec_ledger.mint_token()`, and its digest, `token_digest(token, "answer:" + req)`, is held
  in the supervisor's memory beside the approve digests, so an approve token never answers and
  one run's token never answers another. A run that leaves `blocked` loses both. The token is
  printed once, in the run's row on the supervisor's stdout, as
  `answer it: echo '<token>' | adlc sprint-exec answer --channel skill 'REQ-xxx' '<reply>'`;
  `status` prints the same line with `<token>`. `resume` mints one for every blocked run it
  takes over, and `reissue` accepts a blocked run as it accepts one at the gate, mints a fresh
  one that replaces the last, and tells its caller only that fresh tokens are on the
  dashboard. `reissue` now also carries `answer`'s guards: it is refused from a descendant of
  any live exec process (the nested-launch guard) and while the merge worker is rebasing the
  run. A token is never written to the run record, the ledger, state, a log, an event or a
  prompt.
- *`answer`.* The supervisor checks the token under its lock, after the caller guard, the
  rebasing guard and the status check. A missing, wrong, spent or replaced token is refused
  with `approve`'s wording, plus the `reissue` command; nothing is relaunched, the token held
  is kept, and no Rule B violation is recorded. The token is spent at one commit point in
  `_relaunch`, immediately before the harness starts, so a refusal before it (the adapter gate,
  the prompt build, a surface or trust refusal) leaves the run `blocked` with its token, and a
  start failure ends the run `failed` with the token gone. The engine's own relaunch of a run
  held behind a merged REQ (REQ-485) takes no token and discards it at the same point. The
  client reads one line from standard input; on a terminal it reads without echo, and from a
  pipe that delivers nothing in ten seconds it sends the empty token. `answer --token` is
  refused: nothing is sent, and it exits 2 naming `reissue`.
- *What the run record and the log keep.* Two optional keys, neither carried into
  `pipeline-state.json`: `answers`, a list of
  `{launch, answeredAt, answeredBy, channel, callerPid}` appended at the commit point for each
  accepted `answer`, and `answerRefusals`, the refusals since the run blocked, removed when it
  leaves `blocked`. A run record without them reads as none and 0, so a run blocked under the
  older engine needs no migration. The row shows `refused answers since it blocked: <n>` and
  the last answer. `abort` records `exec.abortedPid`, the kernel's pid for a dispatched `abort`
  and the client's own pid when it acts with no supervisor, and `exec.abortedChannel`, beside
  `exec.abortedBy`; `reject`'s evidence stays `decidedBy`, `channel` and `callerPid` in the
  ledger. The command log gains these events, none carrying a token or digest:
  `answer_token_minted` (cause `blocked`, `resume` or `reissue`), `answer_accepted`,
  `answer_refused` and `dispatch_unverified_peer`.
- *The caller's pid is the kernel's.* `dispatch` uses the peer pid the kernel reports for the
  connection for the caller guard, the nested-launch guard and the `callerPid` it records, and
  never the request's own `callerPid`. When that pid cannot be read, or is zero or negative,
  every operation but `ping` is refused with `dispatch_unverified_peer: <op> refused: the
  kernel reported no process id for the caller, so it cannot be shown to be outside a run`, and
  `abort`'s refusal adds the way round: stop the supervisor, then run `abort` again. The event
  is logged in the named run, with the request's claim under `claimedPid`. Nothing else
  changes, and no Rule B violation is recorded. The supervisor refuses a request that is not a
  JSON object as a bad request. `ping` answers `{"ok": true, "pid": …, "answerTokens": true}`;
  the client reads `answerTokens` before `answer`, and before `reissue` of a blocked run, and
  refuses a supervisor without it, naming `resume`.
- *The self-check.* `run` and `resume` call `Orchestrator.self_check` directly after `bind()`:
  the supervisor connects to its own socket and requires the kernel to report its own pid.
  When it does not, the command is refused naming the reason, before `preflight` and before
  `resume()`, so no run directory is prepared, no run is taken over, no token is minted, and
  the supervisor's directory is removed. The check proves the read for a peer in the
  supervisor's own pid namespace only. It was measured on macOS, from a plain shell and
  between two separate commands of a Claude Code session; nothing has been run on Linux or in
  a Codex launch.
- *The verb census.* `_parser()` is built from one constant, `VERBS`. A test classifies each
  verb as minting, spending or neither, and fails when a minting or spending verb is missing
  from a shipped adapter's `engine_deny`, or when a verb is added that it does not classify.

**What BUG-300 changes.** A close-out is asked for no forge read
(`codex-exec-manual.md`, fact 17). `/wrapup --close-out` rule 1 confirms the feature PR is
`MERGED` with `adlc_forge_pr_view`, sourcing `partials/forge.sh`, and Step 3 sets
`repos[<id>].merged` from the same read. No runner fence makes it, the exec notes forbid
sourcing a partial, and a runner fence could not: REQ-719's PR tie admits only the open PR of
the branch checked out, and the feature PR is merged and on another branch. Launch 13's
close-out ended `blocked` there with nothing changed. The engine's own read after the merge
(`adlc_forge_pr_view <url> --fields state,mergeCommit`, or `verify_pr`'s for a PR merged
behind it) is now the precondition: `_merge_pinned` keeps its state as the PR's `mergedRead`,
the RUN EVIDENCE gives it per PR as ``- <url>: state `MERGED` as the orchestrator read it,
merge commit <sha>``, and `exec_prompt.CLOSEOUT_READ_PAIRS` rewrites rule 1 and the Step 3
item to point there. `close_out` launches nothing, and makes no working copy, when a PR's read
is missing or not `MERGED`: it records `closeOut` `failed` with rule 1's own line,
`close-out refused: <repo> PR <url> is <state>, not MERGED`, `<state>` being `unread` when
the read returned none. The close-out prompt changes on every exec adapter, Claude's
included, since no adapter's session can make the read. The skill and the census goldens are
unchanged. Rule 5's chore PR was left as prose; BUG-301 below closes it.

**What BUG-301 changes.** The engine, not the session, pushes the close-out's commit and opens
its chore PR. Rule 5 told the session to push and to open the chore PR through
`adlc_forge_pr_create`, in prose: the close-out view holds no push fence and no fence that
opens a PR, and the exec notes forbid sourcing a partial. On Codex a plain `git push` has no
exec allow and a forge call runs in the sandbox, which has no network; on Claude `git push` is
admitted but no `.` or `source` is. `exec_prompt.CLOSEOUT_COMMIT_PAIR` now has the session
commit, push nothing, open no PR, and report line 2 as `Chore commit: <sha>`.
`sprint_exec._open_chore_pr` checks that the reported commit is
`refs/heads/chore/REQ-xxx-close-out`'s tip and descends from the integration tip the branch
was cut from (else `closeOut` `failed`, nothing pushed), pushes that oid from the primary repo
(`git push origin <oid>:refs/heads/<branch>`, logged `chore_pushed`), and opens the PR with
`adlc_forge_pr_create --base <ib> --head <branch>`, titled with the commit's subject when it
starts `chore(REQ-xxx): close-out`, else with that prefix (logged `chore_pr_opened`).
`_chore_gate` then gates and merges it as before. A runner fence was the other way: it would
have added a fence to `wrapup/SKILL.md` that the interactive and `/sprint` close-outs also run,
renumbered the wrapup ids in both census goldens, and kept a forge call on the session's side
of REQ-726 BR-10's list. With the engine doing it, the exec file set asks the session for no
forge call and no push at all. The close-out prompt changes on both adapters; the skill and
the census goldens are unchanged. The fake harness's close-out now only commits, as a real
session can (LESSON-891).

**What BUG-303 changes.** A close-out is asked to mark no skill flag
(`codex-exec-manual.md`, fact 18). Step 4's close-out rule told the session to mark the flag's
`jsonl` empty with `"$DELEGATE_TOOLS"/skill-flag.sh mark "$flag" jsonl ""`, in prose. No fence
in the close-out view makes that mark or hands the session a flag, and only a partial sets
`$DELEGATE_TOOLS`. Launch 14's session made a flag file of its own and ran `skill-flag.sh`
outside any fence. Under exec that mark has no reader: step 2's fence, the only one that reads
`jsonl` back, is excised with discovery (close-out rule 4), and the telemetry resolver reads no
`jsonl`. So `exec_prompt.CLOSEOUT_FLAG_PAIR` drops the step and sends the session straight to
Fallback drafting. Giving the session a flag path would not have given it a route, because the
mark would still need a fence that sources the partial: a new fence in `wrapup/SKILL.md`,
renumbering both census goldens, to write a value nothing reads. The skill keeps the mark for
an interactive or `/sprint` close-out. The close-out prompt changes by that one sentence on
both adapters. The pipeline prompt, the skill and the census goldens are unchanged.

**What BUG-304 changes.** An exec session no longer deletes its scratch files. The
refused-line note used to say to remove each one with a plain `rm <path>`. Claude's exec tier
admits no `rm`, so the first Claude run left its `--arg-file` PR body in the tree, and the lite
lane check's clean-tree guard sent the REQ to the full lane. Now, before every launch,
relaunch and close-out, `SprintExec._scratch` makes `.adlc-scratch/` in each working copy, on
every adapter (`exec_surfaces.make_scratch`). The folder holds a `.gitignore` of `*`, which
ignores everything in it, itself included. The launch is refused if git still lists anything
there (`ls-files --cached --others --exclude-standard`), such as a path the branch tracks. The
prompt sends every scratch file to that folder and asks for no delete. Cleanup's `git worktree
remove --force` takes the folder with the working copy. No allow is added, no `rm` deny is
dropped, and no repository config is written.

**What BUG-307 changes.** An exec session is handed the skill flag its telemetry fences take
(`codex-exec-manual.md`, fact 18). The create fence (`proceed/SKILL.md#1`, `wrapup/SKILL.md#3`)
used to print nothing, and its `trap … EXIT` removed the flag and its `start_s` when the fence's
own shell ended. The gate fence's `--arg flag=` could then be filled only by a flag file the
session made itself, as launch 14's did. The resolution fence named no `$flag`, so the census
gave it no value and every exec telemetry record said `no-flag`. Now the create fence prints
`flag=<path>` and sets no trap, and the resolution fence passes `"$flag"` to
`_adlc_emit_step_telemetry` as its third argument, so the census gives it a `flag` value
(`partials/emit-step-telemetry.md`). The session threads the printed path to both later
fences, and the resolver clears the flag. The engine creates nothing: a flag made by the engine
would still need the create fence skipped, its `start_s` marked, and its cleanup owned outside
the skill. Both census goldens change by the four fence ids and the two new `flag` values. The
prompt rewrites and the exec file set are unchanged. A run that stops between the create and
resolution fences now leaves its flag and `.state` file in `$TMPDIR`.

**What REQ-726 changes in the prompt (ADR-8, ADR-9).** `pipeline_prompt` and `closeout_prompt`
take `commit_mode`, the launch's `exec.sandboxCommit.mode`. With `roots` the line after
`REFUSED_LINE_NOTE` is `exec_prompt.SANDBOX_COMMIT_NOTE` in place of `SANDBOXED_GIT_NOTE`: the
session's `git add` and `git commit` run inside the sandbox, and a commit there can print
`error: Unable to create '…/packed-refs.lock': Operation not permitted` (or the same line for
`AUTO_MERGE.lock`) and still exit 0, landed, `git log -1` showing it, which is not a blocker.
With `exits`, and with no mode (Claude records none), the bytes are what they were:
`exec_notes()` is `_EXEC_NOTES` itself, and `test_req726_prompt.py` builds each prompt both
ways and compares them. A mode outside `exec_prompt.COMMIT_MODES` stops the build. The engine
builds the first prompt at the pre-flight and a relaunch's before its surfaces, while
`prepare_surfaces` decides each launch's mode from its working copy, so
`sprint_exec._prompt_follows_launch` writes the prompt again when that decision differs (a
commit hook or signing set up, or a ref packed, since). The close-out's prompt is built after
its surfaces, under its own working copy's mode. BR-10's list is
`tests/test_req726_outside_fence_commands.py`: every command the Codex exec text asks for in a
code span or fence line, read through `fence_census.EXEC_FILES`, the prompt views and notes and
what `fence-run show` prints, is held to one row, `sandbox` (no rule in that mode's rule file
matches it, and it needs neither the network nor a write outside), `exit`, `runner` (a runner
fence holds it), `engine`, `named` (the text's own words say it is not asked for) or `open`.
The close-out's sources are read before BUG-300's and BUG-301's rewrites, and each command
those took over is a row of `TAKEN`. Four prose `git fetch` calls were allows before REQ-726;
in the sandbox a fetch has no network, and an exit would run it on config a sandboxed command
can write (BR-6). So on an adapter that sandboxes what no rule matches,
`sprint_exec._fetch_for_launch` fetches `+refs/heads/<ib>:refs/remotes/origin/<ib>` in each
repo, from its own path and for its own integration branch, through the toolbox before each
pipeline launch and relaunch (a failure is logged `integration_fetch_failed`, the launch goes
on, and its prompt carries `ENGINE_FETCH_FAILED_NOTE` instead, decided before the prompt is
final), and `exec_prompt.SANDBOX_PAIRS`
replaces each of the four sentences with `ENGINE_FETCH_NOTE`: in the pipeline prompt through
`pipeline_parts`, and in `fence-run show agents/pipeline-runner.md` through `show_text`, when
the engine's child environment holds `ADLC_EXEC_UNMATCHED_DEFAULT=sandbox`. That variable
chooses words only. Claude gets neither the call, the variable nor the words. `OPEN` holds the
two commands still without a route, both older than REQ-726 and on every exec adapter.

**What REQ-738 adds to the engine.** The verdict is evidence for the version
`<binary> --version` reports, and only while that version runs the session. `_gate` keeps the
version it read as `exec.checkedVersion` on every run it admits a launch for. On an adapter
that declares `exec.session_record`, after every launch, relaunch and close-out resume, once the
harness has exited, the engine reads the version the session's own record names
(`session_record.py`) and compares it, formatted through `reported_as`, with that value.
The record is bound to the launch as REQ-725 BR-6 binds a probe transcript: the session id
is the one the launch's own output reported and must match `^[A-Za-z0-9-]{1,64}$`; the file
is looked for only in the dated directories `dirs` names for every date the launch's start
and the read have in some time zone (UTC-12 to UTC+14), and exactly one may match; its real path lies inside the
real path of `root`; it is a regular file, opened without following a link; it was written
at or after the launch started (`exec.launchStarted`, taken before the harness starts); and
only its first line is read, at most 1 MiB. A record absent at exit, or whose first line is
not yet complete, is looked for again for 2 s, and the file is never written. A read that
raises is `version-unconfirmed`, never a crash of the supervisor. `match` changes nothing. `version-moved` (the versions
differ) and `version-unconfirmed` (any condition fails, or the gate read no version) end the
run `failed`, reason `other`, with a note naming the result, the launch, the session and the
condition: never at the gate and never `blocked` for an `answer`. A surviving straggler
still leaves the run `blocked`, with the note added, and the next launch is read again. The
close-out reads the record of the launch that created the session, because a Codex resume
records no version: it searches that launch's dates too, since the file stays where the
session was first filed, takes the close-out's start as the floor, so a resume that
appended nothing is not bound, and requires the resume's own output to name the session it
resumed; a non-match fails the close-out before anything is carried back or
pushed. A resume's own process version stays unrecorded, so a resume routed through another
version while the record stays as it was is not caught, and neither is a session that
rewrites its own record from outside the sandbox (an exit, or a user rule that allows the
write): the guard catches the harness routing a launch through another version, not a
session working against it. The run record keeps each read as
`exec.sessionVersion` and `exec.closeOutSessionVersion`, with the record path written
`~`-relative, and the log as `session_version_read`. A run refused here can be started
again once `<binary> --version` names the version the sessions run on.

Under `format: log-lines` (REQ-662 ADR-25, `antigravity`) the record is a log the harness
writes per launch rather than a session file, read by `session_record.read_log_lines` after
every launch, relaunch and close-out launch. The candidates are the files of `root` itself
whose name matches `name`, modified at or after the launch's start, each bound as above; any
candidate that binding refuses refuses the read. Exactly one must hold a line, behind its
`line_header` where one is declared, that begins with an `id_lines` entry for the session, and
that log exactly one line beginning with `version_line`, whose remainder is the version. Where
more than one names the session under `glog`, a log whose first line is timed before the
launch's start is the creating launch's, which `agy` writes to as it shuts down, and is not
read. A log that does not yet name the session or the version is looked for again for 2 s;
every other failure is at once. On `agy` no close-out resumes (`close_out: launch`), so the
close-out reads its own launch's log.

## `adlc agents render` (REQ-516)

Every agent in [`agents/`](../../agents) declares a stable **tier class** in its
frontmatter (`tier:`); the `model:` line is **rendered output**, not hand-edited
(each agent carries a `<!-- ... do not hand-edit -->` comment saying so). This
command stamps the resolved `model:` into each agent file so an adopter can
re-tier every agent from one config block instead of editing 19 files (whose
edits a toolkit pull would clobber).

```bash
adlc agents render            # stamp model: into every agents/*.md from config
adlc agents render --check    # report drift only; write nothing (non-zero exit on drift)
adlc agents render --config /path/to/config.yml   # use a specific config file
```

With **no config**, rendering reproduces today's exact per-agent assignments —
**zero behavior change** for existing installs. The render is idempotent (a second
run produces an empty `git diff`) and atomic per file (temp-write + rename); it
rewrites only the `model:` line and never reflows other frontmatter or body.

### The `agents:` config block

Lives in the shared `~/.claude/adlc/config.yml` (the same file REQ-515 uses for
its `delegate:` block — the two coexist). Two optional sub-maps:

```yaml
agents:
  classes:
    reviewer: sonnet        # move every reviewer-class agent to sonnet
    scanner: haiku
    # explorer / implementer / orchestrator omitted -> shipped defaults
  overrides:
    correctness-reviewer: opus    # per-agent override beats the class mapping
    pipeline-runner: inherit      # drop the model: line -> inherit session model
```

**Resolution precedence (highest wins):** per-agent `overrides` > class `classes`
mapping > the shipped per-agent default. The value `inherit` removes the `model:`
line entirely so the agent inherits the session model. The five tier classes are
`reviewer`, `scanner`, `explorer`, `implementer`, `orchestrator`.

### Allowed values & fail-loud validation

Allowed aliases: `opus`, `sonnet`, `haiku`, `inherit`. Escape hatch: a full model
id (lowercase with a hyphen and a digit, e.g. `claude-opus-4-8`) is passed through
verbatim. **Anything else fails loud** — `adlc agents render` exits non-zero with a
message naming the bad key, the bad value, and the allowed set; no silent
fall-through to a default. Validation runs over the whole config before any file is
written, so an invalid config never half-renders.

### Drift detection

`adlc agents render --check` (read-only) reports any agent whose on-disk `model:`
differs from what the current config would render, exiting non-zero if any drift
exists. The toolkit's `tools/lint-skills` linter calls the **same** `check_drift`
code path, so a hand-edited `model:` is surfaced as staleness in normal linting —
mirroring the `/template-drift` rationale.

### Linux/macOS parity

The engine is pure Python (`os.replace` for atomic writes, no shell), so it behaves
identically under Ubuntu bash and macOS zsh — there is no shell-portability surface
to diverge. The CLI is dogfooded under both `bash -c` and `zsh -c`.

## The `--checks` pre-flight contract (BR-8)

`adlc doctor --checks id1,id2` runs only the named checks (an unknown id is a
hard error listing the valid ids — never a silent no-op). This is the
**skill pre-flight primitive**: a skill that needs to know "is the forge backend
authed?" or "is delegation reachable?" before dispatching work calls
`adlc doctor --checks forge` (or `delegate-gate`) and reads the exit code,
rather than maintaining its own probe shell.

### Sibling-skill audit (BR-8)

REQ-519 audited the existing skills (`/sprint`, `/proceed`, `/wrapup`) for
duplicated environment-probe shell that should converge on doctor. Finding: those
skills currently express their preflight expectations in **prose**, not as
concrete duplicated executable probe code, so there is **no duplicated probe
shell to delete** in this REQ. The `--checks` contract is now available for them
to converge on going forward (e.g. a future REQ replacing a prose "ensure the
forge backend is authed" step with `adlc doctor --checks forge`).

## `forge_config.py` (REQ-520)

A helper module (not a subcommand) whose *imports* are pure standard library — the
YAML parse happens inside the loader, lazily, so importing this module never drags
PyYAML into an import closure that has to work without it (LESSON-395) — backing the forge
adapter (`partials/forge.sh`) and the `forge` doctor check. It reads the `forge:`
block of the shared ADLC config through
[`load_machine_config()`](../delegate/_machine_config.py) — the one loader, the same
call `_common.parse_delegate_config` uses (REQ-609 BR-8); a malformed config is a
non-zero exit naming the path and the reason class, not a silent `{}`. It resolves
the provider with precedence
per-project `.adlc/config.yml` > machine config > `auto` (origin-URL detection,
fail-loud on an unrecognized host), and refuses a key-shaped `forge.auth` value
(BR-6). The loader is taken from this file's own toolkit root. A copy vendored
without `tools/delegate/` beside it (`.adlc/tools/adlc/forge_config.py`) falls
back to `$ADLC_TOOLKIT_ROOT/tools/delegate/_machine_config.py`, accepted only
when that root's own `toolkit_root.py` derives the same root; `lane_check.py`
does the same. With neither, the one stderr line names the paths searched and
the route's fix: `install.sh` on the symlink route, a plugin reinstall on the
plugin route. CLI surface used by the partial and the check:

```bash
python3 tools/adlc/forge_config.py resolve-provider [<repo-dir>]   # prints github|azure-devops
python3 tools/adlc/forge_config.py validate-auth <value>           # exit 2 if key-shaped
```

## `lane_check.py` (REQ-652)

The lite lane's mechanical check (REQ-652 BR-6, architecture ADR-3). It is a
helper module, not a subcommand. `partials/lane-check.sh` (`adlc_lane_check
<worktree> <base-ref>`) is the entry point the skills call. It runs this file by
path, and only the installed toolkit's copy
(`$ADLC_TOOLKIT_ROOT/tools/adlc/lane_check.py`: the clone behind
`~/.claude/skills` on the symlink route, the plugin's cache copy on the plugin
route), never one in the tree under check:

```bash
python3 tools/adlc/lane_check.py --worktree <path> --base origin/<integration-branch>
```

The caller fetches the base first. The check diffs
`git diff --raw -z --no-renames --ignore-submodules=none <base>...HEAD` in the
worktree (which must be a worktree's top level) and evaluates every rule on the
changed files and their file modes.

| Exit | `lane_check=` | Meaning |
|------|---------------|---------|
| 0 | `pass` | no rule failed |
| 1 | `escalate` | at least one rule failed; the REQ leaves the lite lane |
| 2 | `error` | the check could not decide. Callers treat this as an escalation, never a pass (LESSON-581) |

Stdout has one fact per line:

```
lane_check=escalate
files_counted=4
trigger=blocked-path
detail=infra/main.tf
trigger=max-files
detail=4 > 3
```

- `files_counted` is printed on `pass` and `escalate`. It is omitted on `error`,
  because no count was made and a `0` would read as a fact about the diff.
- Each failing fact is one `trigger=` / `detail=` pair. Every rule is evaluated,
  and each blocked or dependency path gets its own pair.
- A `detail` is always one line that `str.splitlines()` cannot split. A
  backslash is written `\\`. Control characters, the Unicode line and paragraph
  separators (U+2028, U+2029), zero-width and bidi marks (U+200B-U+200F, U+061C,
  U+202A-U+202E, U+2066-U+2069), the BOM and undecodable bytes are written as
  `\xNN` / `\uNNNN` escapes.
- An error prints exactly `lane_check=error`, `trigger=check-error` and
  `detail=<reason>`.

These all produce an error:

- a dirty worktree (tracked changes or untracked files)
- a base ref that does not resolve to a commit, or that starts with `-`
- an empty diff against the base (`detail=empty diff against <base>`): a lite REQ
  always has commits, so the base is wrong
- any git failure
- a worktree path that is not a worktree's top level
- a config at the base that cannot be read or fails the schema
- bad arguments. There is no `--help`, because an exit 0 that printed usage would
  read as a pass.
- any exception the module did not plan for

| Trigger | Fails when |
|---------|------------|
| `blocked-path` | a changed file matches `blocked_paths`, case-insensitively. Files excluded from the count are checked too. Also any change whose old or new mode is a symlink (`120000`), as `detail=symlink: <path>`. |
| `dependency` | a changed file's basename is a lockfile or manifest, case-insensitively, anywhere in the tree (`apps/web/package.json`, `requirements-dev.txt`, `build.gradle.kts`). Also any change whose old or new mode is a submodule (`160000`), as `detail=submodule: <path>`. |
| `deploy-units` | the counted files fall in more than one `deploy_units` unit. Each file takes the first glob it matches, and files matching none are ignored. Evaluated only when `deploy_units` is declared. |
| `max-files` | more files are counted than `max_files`. Files matching `count_exclude` are not counted. |

A rename is two changed files, the deletion and the addition. Both are checked
and both are counted. With rename detection on, a move out of a blocked
directory would list only the new path. `--ignore-submodules=none` overrides a
`.gitmodules` `ignore = all`, which would otherwise hide a gitlink change from
the diff.

**Globs** are repo-relative POSIX paths, anchored at the root:

- `*`, `?` and `[...]` stay within one path segment
- `**/` matches zero or more directories
- a trailing `/**` matches everything beneath that directory
- every pattern (defaults and project, all three lists and the `deploy_units`
  keys) is normalized first by `normalize_pattern()`: a leading `./` or `/` is
  dropped, runs of `/` collapse, a trailing `/` becomes `/**`, and a pattern with
  no glob character also matches everything beneath it (`infra` is `infra` or
  `infra/**`). An empty pattern is a schema error.
- `blocked_paths` and the dependency names match case-insensitively;
  `count_exclude` and `deploy_units` are case-sensitive

`fnmatch` alone lets `*` cross `/`, so `glob_match()` matches segment by segment.

**Defaults.** `DEFAULT_BLOCKED_PATHS`, `DEPENDENCY_LOCKFILES`,
`DEPENDENCY_MANIFESTS`, `DEFAULT_COUNT_EXCLUDE` and `DEFAULT_MAX_FILES` are the
source of truth. `partials/lane-check.md` lists them between
`<!-- lane-defaults <name> -->` markers, and a test fails when the two disagree.

**Config.** The check reads `lanes.lite` from `.adlc/config.yml` **as committed
at the base ref** (`git ls-tree` / `git cat-file`), never from the worktree's
disk, so the branch under check cannot loosen its own limits, by a commit,
`skip-worktree`, or a gitignored local copy. The shape is documented in
[`templates/config-template.yml`](../../templates/config-template.yml) and
`partials/lane-check.md`.

- Absent at the base, the defaults apply. A symlink, a directory or a submodule
  in its place, or a file over 64 KiB, is an error.
- A file whose bytes contain no `lanes` (nor a backslash or NUL, through which a
  YAML escape or a UTF-16 encoding could spell it) is never parsed, so the
  defaults apply even on an interpreter without PyYAML. Mentions on whole-line
  comments are skipped, so a copy of the config template, whose example block is
  commented out, is not parsed either. Every other file is parsed.
- Parsing goes through the shared loader,
  [`load_machine_config()`](../delegate/_machine_config.py), located and executed
  by path the way `forge_config.py` does it, and handed the bytes in a private
  temporary file. That loader refuses duplicate keys, aliases and merge keys
  anywhere in the document.
- Every loader refusal is an error here, `dependency-missing` included. Unlike
  `forge_config.py`, the lane check does not treat a missing PyYAML as
  "unconfigured".
- The section is then checked against a closed schema. `max_files` must be an
  integer >= 1 (a boolean is refused). `blocked_paths` and `count_exclude` must
  be lists of strings. `deploy_units` must map strings to strings. An unknown
  key, a wrong type or an empty pattern is an error.
- A key written with no value counts as unwritten, the same rule the forge reader
  follows.
- `blocked_paths` and `count_exclude` extend the defaults. `max_files` replaces
  the default.

**Git hardening.** Every git run drops `GIT_DIR`, `GIT_WORK_TREE`,
`GIT_INDEX_FILE` and the other repository-redirecting variables, the
config-injecting ones (`GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_COUNT`,
`GIT_CONFIG_KEY_*`, `GIT_CONFIG_VALUE_*`, `GIT_CONFIG_GLOBAL`,
`GIT_CONFIG_SYSTEM`) and the history-rewriting ones (`GIT_GRAFT_FILE`,
`GIT_SHALLOW_FILE`, `GIT_REPLACE_REF_BASE`). It sets `GIT_NO_REPLACE_OBJECTS=1`
and passes `--no-replace-objects`, `--no-optional-locks` and
`-c core.fsmonitor=false`.

**Tests.** `tools/adlc/tests/test_lane_check.py`. The config cases need PyYAML
and skip without it, so the authoritative run is under the delegate venv, with
`ADLC_REQUIRE_PYYAML=1` turning any such skip into a failure:

```bash
ADLC_REQUIRE_PYYAML=1 ~/.claude/delegate-venv/bin/python3 -m pytest tools/adlc/tests/test_lane_check.py
```

## `lessons.py` (REQ-647)

LessonSet selection for the phases that act on lessons: `/proceed` Step 0,
each Phase-4 task, Phase 5, `/bugfix` Phase 2, and the sprint workflow engine's
retrieval leaves. A helper module, not a subcommand. `partials/lessons.sh`
(`adlc_lessons <subcommand> …`) is the entry point the skills call; it runs the
installed toolkit's copy (`$ADLC_TOOLKIT_ROOT/tools/adlc/lessons.py`).
Standard library only.

```bash
python3 tools/adlc/lessons.py select --set step0|task|phase5|bugfix --root <dir> \
    --spec <requirement.md> [--component <c>]... [--task-id TASK-nnn] \
    [--state-out <pipeline-state.json>] [--fresh|--reuse] [--format text|json] [--with-text]
python3 tools/adlc/lessons.py text <LESSON-nnn-slug.md>
python3 tools/adlc/lessons.py log-line --state <file> --key step0|phase5|tasks.TASK-nnn --root <dir>
python3 tools/adlc/lessons.py ack-check --state <file> --root <dir> --worktree <dir> --base <ref>
```

The caller passes the components of the paths being touched (the `/review`
Step 1.7a inference); the engine adds their ancestors and does the rest: the
`/spec` Step 1.6 score, the per-task recency rule, the caps, the 40-line loaded
text, the `pipeline-state.json` `lessons` record, the BR-10 log line and the
BR-4 acknowledgement check. Exit 0 on success; any usage or I/O error is exit 2
with one `lessons: unavailable — <reason>` line, which callers log before
carrying on without lessons. Contract: `partials/lessons.md`.

**Tests.** `tools/adlc/tests/test_lessons.py`. The corpus cases (the LESSON-604
reproduction, the 40-line cap over every lesson) read this repo's own
`.adlc/knowledge/lessons`.

## `regression_check.py` (REQ-691)

The regression-test check: it reads a project's `bugfix.regression_test`
setting and sorts its bug reports into passed, waived, legacy and failed
(REQ-691 architecture ADR-691-A to ADR-691-D). People and CI run it as
`adlc regression-check`; skill fences reach it through
`partials/regression-check.sh`, which runs the installed toolkit's copy. It
reads `.adlc/` under `--root`, which defaults to the current directory, and
writes nothing. Standard library only, plus the sibling `harness_yaml.py`.

```bash
adlc regression-check mode  [--root DIR] [--base REF]
adlc regression-check check [--root DIR] [--base REF] [--require-recorded] [BUG-nnn ...]
```

| Verb | First line | rc |
|---|---|---|
| `mode` | `regression-test: required` or `off`, then a line saying whether the key was set, absent, or there is no config | 0; 2 with `regression-test: error` |
| `check` | `regression-check: pass` / `fail`, then `passed=N waived=N legacy=N failed=N`, then one `BUG-nnn: <reason>` line per failed bug | 0 pass, 1 fail |
| `check`, off project | `regression-check: off`, then a line saying regression tests are off; no bug report is opened | 0 |
| either, error | `regression-check: error` (or `regression-test: error`), then the reason; no counts line, because none was made | 2 |

**The setting.** Read from `.adlc/config.yml` in the working tree, or, with
`--base REF`, from the copy committed at `REF` and never from the disk. A gate
that reads the tree under check lets the fix branch switch its own gate off or
re-point a sibling, so `/bugfix`'s Gate passes
`--base refs/remotes/origin/<integration-branch>` (the rule `lane_check.py`
follows). The setting and `repos:` both come from `REF`, read with
`git ls-tree` and `git cat-file` at the root's repo-relative prefix, so a
project in a subdirectory reads its own config. The bug reports and test files
still come from the working tree and the index. `REF` must be a full ref,
`refs/remotes/<remote>/<branch>` or `refs/heads/<branch>`, in
`A-Z a-z 0-9 . _ / -`, with no `..`, no empty or dot-led component and no
`.lock`. A short name is a usage error because git resolves `origin/main` to a
tag of that name before the remote-tracking branch, so a tag could choose the
config the gate reads; `HEAD`, `FETCH_HEAD`, `ORIG_HEAD` and a bare sha are
usage errors too. `REF` is resolved with `git show-ref --verify`, which takes
it exactly as written: a missing `refs/remotes/origin/main` is rc 2, never
`refs/tags/refs/remotes/origin/main`, where plain `rev-parse` would fall
through. A config that is a symlink, a directory or a submodule at `REF` is rc
2. No config at `REF` is `off`, and the line says `does not exist at REF`.

A missing config is `off`. So is one that names neither `regression_test` nor
`bugfix` outside whole-line comments, and it is not parsed (the `lane_check.py`
byte prefilter: a backslash or a NUL on a non-comment line also forces a
parse). Otherwise the file is parsed with `harness_yaml.loads`, so no PyYAML is
needed. If the YAML subset refuses the file, it stops the caller only when the
file may still define the setting. That means `regression_test` written as a
key anywhere, `bugfix` as a top-level or flow key, or a double-quoted key
holding a backslash (an escape could spell either). Otherwise the parse
failure came from something else, such as a backslash in a value, a `>` block
or an anchor, and the setting is `off`. A parsed `bugfix` must be a mapping
whose only key is `regression_test`, set to `required` or `off`. Anything
else is rc 2, naming the key, the value and the two allowed values. That
includes a typo such as `regresion_test`, and a `bugfix:` whose every child is
commented out. To turn the check off, delete the block or set `off`. A config
that is not UTF-8, or whose path resolves outside the root through a symlink,
is rc 2. An unreadable setting is never read as `off`.

**The bugs.** Without ids, every `.adlc/bugs/BUG-*.md` whose status is
`resolved` or `closed`; with ids, exactly those reports, whatever their status,
and an id with no report fails. Frontmatter is read by the engine's own strict
one-line reader, not `lessons.py`'s lenient one. A key given twice, a block
list, an unclosed quote or flow list, a misspelt key and a wrong type each fail
the report. `regression_tests` is a flow list of paths. `regression_waiver` is
a quoted string, because readers type a plain `false`, `0` or `reason: x`
differently, and some cut it at ` #`. An unquoted waiver fails as the wrong
type. An empty list, an empty string (`""`) and an empty value all count as
absent, so a report copied from the bug template and never filled reads as
legacy. An indented line that names a read key is a misspelling only when no
block is open above it. Under `deploy:` or inside a `notes: |` block, a line
such as `  status: live` is not the report's status. A bug report that is a
symlink fails without being read. A `.adlc` or `.adlc/bugs` that resolves
outside the root is rc 2. When two reports carry one id, an unnamed run fails
each one in scope with the same reason a named run gives.

| Result | When |
|---|---|
| passed | `regression_tests` lists at least one path, and every path passes the rules below |
| waived | `regression_waiver` is non-blank and `regression_tests` is empty |
| legacy | neither is present. Reported, never failed, unless `--require-recorded` (which `/bugfix` Phase 6 passes) |
| failed | anything else: both set, a whitespace-only waiver with no tests, a bad path, a malformed field |

**The path rules.** A path is relative to its repository: no leading `/`, no
`..` segment. It must exist, not be a symlink, resolve inside the repository,
be a regular file, be tracked (`git ls-files --error-unmatch` with literal
pathspecs), and its working-tree bytes must cite the bug id as `BUG-<n>` with
no digit after it, so `BUG-26` never matches `BUG-261`. With
`--require-recorded` it must also be committed in its repository's `HEAD`
(`git cat-file` at `HEAD:./<path>`, relative to the project's or the sibling's
directory), as a regular file (a committed symlink fails with `is not committed
as a regular file (HEAD)`), and that committed copy must cite the id too. A test that is only
staged fails with `is not committed (not in HEAD)`, and one whose citation is
only in the working tree with `does not cite BUG-nnn in its committed copy
(HEAD)`: what merges is the commits, and `/bugfix`'s clean-tree guard covers
only the primary checkout, not a sibling's. A cross-repo entry is
`<repo-id>:<path>`, resolved through `repos.<repo-id>.path` in the same config.
An absolute path is used as written. A relative path resolves from the
project's directory in its repository's main worktree, the way `/proceed`
resolves it from the primary checkout. The main worktree is the parent of
`git rev-parse --git-common-dir`, the rule `partials/id-alloc.sh` uses for
BUG-210, plus the root's repo-relative prefix. So `../api` finds the same
sibling from `/bugfix`'s fix worktree under `.worktrees/` as from the primary.
A root that is its repository's main checkout, or is in no git work tree,
resolves from itself. The primary's own id (`primary: true`) and no prefix both
mean this repo. An undeclared id or a sibling that isn't cloned fails, naming
it.

Under `--require-recorded` the bug report itself must also be committed as it
stands: its bytes on disk must equal a regular file at `HEAD`, or it fails with
`the bug report is not committed (not in HEAD); commit it` or `the bug report
differs from its committed copy (HEAD); commit it`. The report is read from the
working tree, and `git status`, which `/bugfix`'s clean-tree guard trusts, says
nothing about a file marked `skip-worktree` or `assume-unchanged`, so a waiver
written only on disk would otherwise be judged though the PR merges the commits.

The verdict on each bug depends only on the working tree, git's index and,
under `--require-recorded`, each repository's own `HEAD`. The engine never
fetches and never diffs. The only other ref it reads is the one a caller names
with `--base`, and only for the config, so two branches with the same bugs and
tests get the same answer. Output names bug ids, the paths a report
lists and reasons. It never names a file's contents, a symlink's target or the
root's absolute path.

**Tests.** `tools/adlc/tests/test_regression_check.py`. Every case builds its
repository, `.adlc/bugs/` and config under `tmp_path`, because a fixture bug
report in this tree would become a real BUG record.

## `test_baseline.py` (REQ-743)

The test baseline and targeted test selection. People run it as `adlc tests`; skill
fences run the installed toolkit's copy directly (`proceed/phases-tests.md`), and shell
callers can use `partials/tests-diff.sh` (contract: `partials/tests-diff.md`). Standard library only, plus the siblings
`harness_yaml.py` and `adlc_home.py`. It refuses a `--root` that contains the engine
itself, so it never judges its own copy.

```bash
adlc tests select --base REF [--root DIR] [--full]
adlc tests diff   --base REF [--root DIR] [--full]
adlc tests gate   --base REF --state FILE [--root DIR]
```

`REF` is a full ref; the base commit is `git merge-base HEAD REF`. Suites are
discovered (`tests/` with `test_*.py`, `*.test.js` or `run.sh`, and
`tools/lint-skills/check.py`) and extended by `tests.suites` and `tests.map` in
`.adlc/config.yml` at the base commit. `RUNNERS` is the one table of runners, selector
shapes and test-ID formats. A test ID names the test, never its output: a `run-sh` ID is
`<shell>:<harness>:<check>`, where `<check>` is the `PASS:`/`FAIL:` line's text up to
its first diagnostic parenthetical (` (= …)`, ` (expected …`, ` (got …`, ` (no '…'`,
` (<label>: …`, a measured value such as ` (1s)`), with any `mktemp` directory still in
it (`/tmp/<prefix>.<random>`, macOS's `/var/folders/…/T/…` or `$TMPDIR/…`) read as
`<prefix>.XXXXXX`. A check's pass
and failure lines then share an ID, and a temp path never makes it new (BUG-337).
Changing this rule changes the engine's hash, so baselines cached under the old rule
are never reused. The baseline is cached in
`<ADLC_HOME>/cache/test-baselines/<baseSha>-<toolSha16>.json`, built lazily per selector
in a detached worktree at the base, and merged under a lock with an atomic rename.

Each suite's run, at the base and on the branch, has a time budget: `timeout` on its
`tests.suites` entry (an entry holding only `timeout` keeps the discovered suite and sets
its budget), else `tests.timeout`, else `DEFAULT_SUITE_TIMEOUT` (3600 seconds). A suite
out of time has its whole process group killed and is an error naming it: `NEW <suite
NAME timed out after Ns>` on the branch, an unavailable baseline (`unjudged`) at the
base. A stuck test never stalls the gate and never passes it.

| Verb | First line | rc |
|---|---|---|
| `select` | `tests-select: targeted \| whole` | 0 |
| `diff` | `tests-diff: pass` / `fail` / `unjudged` | 0 / 1 / 3 |
| `gate` | `tests-gate: pass` / `back to Step C (failure N of 2)` / `test failures — …` | 0 / 1 / 3 |
| any | `tests-<verb>: error`, then one reason line | 2 |

**Tests.** `tools/adlc/tests/test_test_baseline_select.py` and
`tools/adlc/tests/test_test_baseline_diff.py` (fixture git repositories under
`tmp_path`, `ADLC_HOME` sandboxed), and `partials/tests/tests-diff.test.sh` for the
wrapper.

## `base_check.py` (REQ-747)

The rolling base check. Skill fences run the installed toolkit's copy directly
(`proceed/phases-base-check.md`); the workflow engine's leaves run the same command.
Standard library only; the trial merge is the toolkit's own `partials/trial-merge.sh`.

```bash
python3 tools/adlc/base_check.py check     --root WT --integration-branch IB --state FILE --phase {4,5,7} [--tier N] [--context solo|unattended|exec-sandboxed] [--ahead-path GLOB]...
python3 tools/adlc/base_check.py resolved  --root WT --integration-branch IB --state FILE --phase P --file PATH... --resolved-by runner|user --strategy manual|both-sides-append
python3 tools/adlc/base_check.py abort     --root WT --integration-branch IB --state FILE --phase P --file PATH...
python3 tools/adlc/base_check.py footprint --root WT --integration-branch IB --spec FILE [--tasks-dir DIR]
```

`check` fetches `origin/IB` (not under `exec-sandboxed` or `--no-fetch`), trial-merges
it, and computes the overlap: the paths changed by both `merge-base..origin/IB` and
`merge-base..HEAD`. A clean overlap is merged with a merge commit. A conflict on an
`--ahead-path` (an in-flight REQ ranked ahead), or at Phase 7 in a solo run, is
`blocked` with nothing merged; any other conflict is left in progress for the caller.

| Verb | First line | rc |
|---|---|---|
| `check` | `base-check: none` / `merged-base` | 0 |
| `check` | `base-check: conflict` (one `CONFLICT <path>` line each) | 1 |
| `check` | `base-check: setup-error — …` (a failed fetch, a dirty tree, a merge that cannot start) | 3 |
| `check` | `base-check: blocked — in-flight` / `phase-7-conflict` | 4 |
| `resolved` | `base-check: merged-base` / `not resolved` (one `PROBLEM` line each) | 0 / 1 |
| `abort` | `base-check: blocked — unresolved` | 0 |
| `footprint` | `base footprint: …` (advisory; `BASE-MOVED <sha> <subject>` lines) | 0 |
| any but `footprint` | `base-check: error`, then one reason line | 2 |

Every outcome but `conflict` appends one `baseChecks` entry to `--state`; `resolved`
also appends the `conflictsResolved` entry, in the same atomic write.

**Tests.** `tools/adlc/tests/test_base_check.py` (a bare origin and a clone under
`tmp_path`, real fetches and merges) and `tools/adlc/tests/test_req747_base_check_exec.py`
(the exec delivery).

## `task_lint.py` (REQ-746)

One stdlib engine for two pipeline questions, run from ToolkitRoot (never a copy in the
tree under check, LESSON-718):

- **`lint --spec <requirement.md>`** checks the REQ's task set. Task frontmatter is read
  with `lessons.read_frontmatter`, the pipeline's reader, and every line it would skip or
  misread blocks (a block-style list, a repeated key, a non-key line). Blockers: a
  missing key, an `id` or `parent` that does not match, an unknown dependency id, a
  dependency cycle, a task with no file under `## Files to Create/Modify`, in cross-repo
  mode a missing or undeclared `repo:`, a `contracts:` name absent from
  `architecture.md`'s `## Shared Contracts`, and a Shared Contracts row that does not
  parse. Warnings: BR/AC obligation coverage and benign paths (REQ-595), more than 3
  dependencies, no task on the primary, `## Files` coverage, and a missing Shared
  Contracts section (a REQ architected before REQ-746). `/architect` Step 4.6 runs it at
  most three times before it returns; `/validate` "Validating Tasks" runs it too.
- **`tier-check --root <worktree> --spec <requirement.md> --integration-branch <b>`**
  scans the string literals (between matching `"`, `'` or backticks on one line) on the
  lines the branch added since its merge-base with `origin/<b>`, outside `.adlc/specs/`.
  A literal that differs from a listed value only by case, `-`, `_`, spaces or one
  trailing `s` is a `VARIANT` and blocks, unless it is exactly a listed value of some
  contract. A near miss (edit distance 2, values of 6+ characters) in a producer's or
  consumer's file is `ADVISORY`. Phase 4 runs it after each tier.

The first line is the verdict (`task-lint: pass|blocked|error`, `tier-check:
pass|blocked|error`); exit 0, 1, or 2, and 2 is never a pass. Tests:
`tests/test_task_lint.py`, `tests/test_task_lint_tier.py`.

## `panel_route.py` (REQ-745)

The Phase-5 router: it decides from the diff which of the four routable reviewers
(quality-reviewer, architecture-reviewer, test-auditor, security-auditor) Step A dispatches,
and records every skip. The reflector and correctness-reviewer are always dispatched. Code
decides each skip; a model never does. Stdlib only, plus `harness_yaml` for the project
config.

```bash
python3 tools/adlc/panel_route.py route      --root WT --base REV --state FILE --repo-id ID [--touched-repos N] [--candidate-dim DIM]... [--inline] [--json]
python3 tools/adlc/panel_route.py record-all --state FILE --repo-id ID --reason TEXT [--inline] [--rerouted]
python3 tools/adlc/panel_route.py reroute    --root WT --base REV --state FILE --repo-id ID [--touched-repos N] [--candidate-dim DIM]... [--inline] [--json]
python3 tools/adlc/panel_route.py check      --root WT --base REV --state FILE --repo-id ID [--touched-repos N] [--candidate-dim DIM]...
python3 tools/adlc/panel_route.py ran        --state FILE --repo-id ID --agent AGENT [--agent AGENT]...
python3 tools/adlc/panel_route.py pr-section --state FILE
python3 tools/adlc/panel_route.py replay     --panel FILE... --root R --base REV --head REV
```

**Routing.** The diff is `merge-base(base, HEAD)..HEAD`. Each changed path gets a class
(prose, code, data, harness Markdown, or unclassified) and facts read at the base: a fenced
code edit, a frontmatter edit, a test file, named by a test (`git grep` at the base),
generated (`git check-attr --source=<base>`), its component and whether it changes a public
surface. A rule skips its reviewer only when every path allows it:

| rule | skips | when |
|------|-------|------|
| `security-prose-only` | security-auditor | every path is prose, with no fence or frontmatter edit and no file that grants or configures access |
| `tests-no-testable-source` | test-auditor | every path is prose, with no fence or frontmatter edit, no test file, and none named by a test at the base |
| `architecture-single-component` | architecture-reviewer | one repo, one component, no public surface change |
| `quality-generated-only` | quality-reviewer | every path is marked generated at the base |

A path is prose only when it is Markdown or plain text that nothing executes or reads as
instructions: a dependency manifest (lane_check's list, `*requirements*.txt`,
`*constraints*.txt`, anything under a `requirements/` or `constraints/` directory) is data
that grants access, `CMakeLists.txt` is code, and Markdown under a harness directory at any
depth (`.claude`, `.codex`, `.gemini`, `.github`, `.cursor`, `.agents`, `commands`), an
instruction file in any case (`AGENTS.md`, `AGENTS.override.md`, `CLAUDE.md`, `GEMINI.md`,
`*.instructions.md`, `.github/copilot-instructions.md`), `.adlc/ETHOS.md`,
`.adlc/context/**`, `.adlc/knowledge/**` and `partials/**` is harness Markdown. A fence is
found behind list-item and blockquote markers (`1. ```sh`, `> ```sh`), a backtick fence's
info string holds no backtick, and only a closer at the opener's column and quote depth
closes it; an unclosed fence or front matter runs to the end of the file.

Only the base's `.gitattributes` marks a path generated: `core.attributesFile` and the
system attributes file are switched off, and a non-empty `$GIT_DIR/info/attributes`, or a
`check-attr` that fails (`--source` needs git 2.40), makes nothing generated, with a
stderr note. Diffs run with `--no-textconv` and `--no-ext-diff`.

An unclassified path (a control character in its name included), a change to
`.adlc/config.yml` or `.gitattributes` (in any case), uncommitted or untracked changes in
the work tree (`git status --untracked-files=all`), or an ambiguous `--base` dispatches
everyone. Ignored files do not count as uncommitted, and neither do the files the pipeline
writes, matched case-sensitively whether or not they are ignored or tracked:
`.adlc/specs/*/pipeline-state.json`, `.adlc/specs/*/arbiter-*.json`,
`.adlc/specs/*/adversary-*.json`, `.adlc/specs/*/innovate-*.json` (`*` is one path
segment), anything under `.adlc/.session/`, and the `--state` file when it lies under
`--root`. A control character here is C0, DEL, C1 (U+0080–U+009F), U+2028 or U+2029. `--base` resolves `<remote>/<branch>` to
`refs/remotes/<remote>/<branch>` when that remote exists, never to a local branch of the
same name; a short name that is more than one of a branch, a remote-tracking ref and a tag
is ambiguous. `proceed.panel.dispatch` in `.adlc/config.yml` (read at the base) and each
`--candidate-dim` (a validated pre-pass candidate, BR-14) can only dispatch a reviewer a
rule would skip; a config entry that would widen a rule is refused with a line naming it.

**Record.** `route` replaces the repo's six `verify.panel` entries in the state file in one
atomic write: `{agent, repo, status, at}`, plus `rule` and `reason` on a skip or `model` on a
dispatch (`inline` with `--inline`). `reroute` turns each recorded skip the current diff no
longer allows into a dispatch marked `rerouted: true`, never the other way. With no entries
for the repo it routes afresh, records the whole route, and marks each routable reviewer it
dispatches `rerouted: true`; it prints (and its `--json` `dispatch` lists) only those,
or `reroute: none`. `ran` records that the named re-routed reviewers ran (`ran: true`), an
attestation the caller makes; `check` fails on a rerouted entry without it.
`record-all --rerouted`, the fallback when `reroute` fails, dispatches each recorded skip
as `rerouted: true` (rule and reason kept) and keeps the other entries; with no entries it
is plain `record-all`. A rewrite (`route`, plain `record-all`) never erases a re-route
obligation: an agent that was `rerouted: true` keeps it and its `ran`, and stays dispatched
even when the new route would skip it. Every reader ignores an entry whose `agent` is not
a panel member. `check` writes nothing. Every printed path or reason has its control
characters written as `\xNN` (`\uNNNN` above U+00FF). `--reason` and `--repo-id` must be
a non-empty single line with no control character and no leading or trailing space, and
no option may be abbreviated (exit 2).

**Base loading (BR-9, LESSON-718).** When the tree holds `tools/adlc/panel_route.py` (the
toolkit routing its own review), the router runs the copy at `--base` instead. The copy
it runs is handed `_ADLC_BASE_LOADED` in its namespace, which stops a second hop; an
inherited `ADLC_PANEL_ROUTE_BASE_LOADED` is ignored, and the variable is set only while the
base copy runs, for an older copy that knows only it. The dirty-tree and ambiguous-base
checks run in the installed copy before the hop. A base with no router dispatches
everyone; a base router that raises, exits without an integer, or prints nothing
dispatches everyone too (`check`: one `panel check` line naming the failure, exit 1). The
installed copy adds the `rerouted but not recorded as run` lines to a base router's
`check`. `replay` judges the current router and never hops.

| verb | stdout | exit |
|------|--------|------|
| `route` | `dispatch <agent> <model>` / `skip <agent> <rule>: <reason>` per member, or one JSON line with `--json` | 0 |
| `record-all` | `panel route: <ID> whole panel dispatched (<reason>)` | 0 |
| `reroute` | `dispatch <agent> <model>` per flipped skip (with no entries, per routable reviewer the fresh route dispatches), or `reroute: none` | 0 |
| `record-all --rerouted` | `panel route: <ID> whole panel dispatched (<reason>)` | 0 |
| `ran` | `panel ran: <ID> <agent>...` | 0 |
| `ran` | stderr `panel route: <ID> <agent> was not rerouted`, nothing written | 2 |
| `check` | `panel check: ok` | 0 |
| `check` | one line per problem, in this order: `panel check: <ID> the work tree has uncommitted changes`, `panel check: <ID> base <base> is ambiguous`, `panel check: <ID> the router at <base> failed …` (a hop), `panel check: <ID> <agent> skipped by <rule> no longer holds`, `panel check: <ID> <agent> rerouted but not recorded as run` | 1 |
| `pr-section` | `### Panel route`, one line per skip | 0 |
| `replay` | `lost <ref> ...` per lost upheld finding, then `rule <id> fired <n>` (and `not exercised`) | 0, or 1 when a finding is lost |
| any | a usage or I/O error on stderr, nothing written | 2 |

Every failure dispatches the whole panel (ADR-4).

**Tests.** `tools/adlc/tests/test_panel_route.py` (git repos under `tmp_path`; the pilot
replay runs only when REQ-740's commits are in the clone, and says so when they are not)
and `tools/adlc/tests/test_req745_panel_route_text.py` (the pipeline text and the exec
delivery).

## Running the tests

```bash
python3 -m pytest tools/adlc/tests
```

Fully offline (no network, no real `~/.claude` mutation) — checks are driven with
`tmp_path` fixtures and injected `Profile`s, so the same suite runs identically on
macOS and Linux.

The TOML reader's corpus (`test_toml_corpus.py`) runs on every interpreter. Its
differential test (`test_toml_differential.py`) holds the reader to `tomllib`, which
Python 3.11 and later have, and skips with a reason naming the module on an interpreter
without it. `ADLC_REQUIRE_TOMLLIB=1` turns that skip into a failure, and a release runs
both files that way (`RELEASING.md`, step 1):

```bash
ADLC_REQUIRE_TOMLLIB=1 python3.11 -m pytest tools/adlc/tests/test_toml_corpus.py tools/adlc/tests/test_toml_differential.py -q
```

## install.sh test notes (the ACs, dogfooded)

`install.sh`'s idempotency / dry-run / repair behavior is validated by
dogfooding against a sandbox `HOME` so the real machine is never touched:

```bash
SB="$(mktemp -d)"                       # sandbox HOME
HOME="$SB" ./install.sh                 # first run: N actions
HOME="$SB" ./install.sh                 # second run: 0 actions (idempotent, BR-1)
HOME="$SB" ./install.sh --dry-run       # plan only, no change (AC-7)
# Move the clone, then: ./install.sh --repair re-stamps the shim with the new
# path; `grep -c <old-path> ~/bin/adlc` returns 0 (AC-4, no stale paths).
```

Since REQ-654 the whole installer also runs in sandbox clones under pytest:
[`tests/test_install_home.py`](tests/test_install_home.py) builds a throwaway clone
with **no git remote** (so the closing doctor's `reservations` check SKIPs rather
than pushing) and covers the first and second run on a healthy install, an
overridden `ADLC_HOME`, the skills view tracking an added and a removed skill, a
pre-existing `~/.agents/skills` of the user's own, `--dry-run`, and `--repair`
after a clone move.

## `phase_cmd.py` (REQ-748)

`adlc phase <verb> --state <the run's pipeline-state.json> [--outcome-state <the primary-path copy>]` performs, in one process and
in a fixed order, every record the `/proceed` text makes at one boundary. It changes no
record: the run-outcome records go through `tools/delegate/emit-run-outcome.sh` and the
lessons log-line through `lessons.py log-line`, both run from this CLI's own toolkit root
(REQ-669, LESSON-718); only the Gate Protocol and `phase4` fields, which had no code writer,
are written here, atomically.

| Verb | Records, in order |
|------|-------------------|
| `start N` | the Gate Protocol check only (a resume) |
| `end 0 --run fresh\|resume` | gate update, then R1 (R1 runs even when Step 0 is already recorded, as on a lite run) |
| `end N` (1–7) `[--validate-attempts n]` | gate update, then R2's attempt count re-recorded at 1 and 3, and at 5 the `phase5` lessons log-line |
| `task-start TASK` | `phase4.currentTask` |
| `task-done TASK [--failed yes]` | `phase4.completedTasks` (or `failedTasks`), then the task's lessons log-line |
| `carry` | R4 |
| `end 8 [--merge-commit SHA]` | the terminal record, in the primary-path copy |
| `terminal --terminal T --engine solo\|legacy\|exec [--reason R]` | R5 |

The gate and `phase4` fields go to `--state`; the run-outcome and lessons records and `end 8`'s terminal record to `--outcome-state` (derived from `--state`'s `repos` block when left out). A boundary the state already records is a no-op that reprints its lines and exits 0; it is
checked before the gate, so a replayed `end 3` never meets the STOP. A gate check that
fails prints the Gate Protocol's STOP message, writes nothing and exits 1. A run-outcome
record that fails prints its `run-outcome:` line and the call goes on. Each option takes a
value and an empty value is absent, so a routed fence binds it through a quoted placeholder
(LESSON-972). `--engine workflow` is the workflow engine, which keeps no Gate Protocol: `end N`
writes the leaves' `agentUsage` (`--usage`) and the `phaseHistory` entry, and `task-done` the
`phase4` append, with no gate check. Exit codes: 0, 1 (gate refused or state unreadable), 2
(usage).
