# ADLC Toolkit

<!-- first-screen: what -->

ADLC Toolkit is a set of [Claude Code](https://claude.com/claude-code) skills, agents and templates that take a change from a written requirement to a merged pull request.

<!-- first-screen: outcomes -->

A run leaves three things in your repository:

- **A validated spec.** `/adlc:spec` writes the requirement, and `/adlc:proceed` validates it before building. A small change on the lite lane skips that separate validation step.
- **A reviewed PR.** `/adlc:proceed` implements the change, reviews the diff and opens the pull request.
- **A captured lesson.** `/adlc:wrapup` records what the run taught, or gives a one-line reason when it taught nothing new.

<!-- first-screen: install -->

Install it with two commands in your own terminal:

```bash
claude plugin marketplace add atelier-fashion/adlc-toolkit
claude plugin install adlc@adlc-toolkit
```

Next, the [quickstart](docs/quickstart.md) takes you from install to a merged pull request in a sample project.

## Install

This repo is both the marketplace (`adlc-toolkit`) and the plugin (`adlc`). Start a new Claude Code session after installing. On this route every skill is namespaced: type `/adlc:<skill>`, for example `/adlc:init`, `/adlc:spec` or `/adlc:proceed`. The toolkit's agents are registered as `adlc:<name>`. The skill table below uses the bare names; add the `adlc:` prefix on the plugin route.

The plugin's version is pinned to this repo's `VERSION`, so it changes only when a release is cut, not on every merge; you get a new release when you update (see [Updating](#updating)). Contributors and the maintainer use a symlink live install instead, described under [Contributing and live install](#contributing-and-live-install). Use one route per machine, not both (see [Known limitations](#known-limitations)).

**Did it work?** `adlc doctor` checks every dependency end to end and prints a copy-pasteable fix for anything that fails. On the plugin route, run it by path from any terminal once a Claude Code session has started (the session's start hook writes the pointer file this line reads):

```bash
"$(cat ~/.claude/adlc/plugin-root)/scripts/adlc" doctor
```

Inside a Claude Code session the same hook also appends the plugin's `scripts/` directory to the shell's PATH, so skills can run plain `adlc` (see the loader table below for how far that is verified).

On the plugin route, the four checks that inspect the symlink install (`skills-symlink`, `agents-symlink`, `toolkit-clean`, `path-shims`) print SKIP with a notice. Two checks cover the routes themselves:

- **`plugin-route`** reports which route the doctor runs on and its version. On the plugin route it checks that this is the copy Claude Code loads, that `~/.claude/adlc/plugin-root` names it, and that `scripts/adlc` is executable and, inside a Claude Code session, on PATH. Its fixes re-run what the hook does (`CLAUDE_PLUGIN_ROOT='<root>' sh '<root>/scripts/session-start.sh'`, or just start a new session), `chmod +x '<root>/scripts/adlc'`, or reinstall (`claude plugin uninstall adlc@adlc-toolkit && claude plugin install adlc@adlc-toolkit`). When the doctor cannot read the install record, it fails and points at `claude plugin details adlc`.
- **`doubled-install`** fails when the symlink install and the plugin are both installed. It prints one fix for each way out: `claude plugin uninstall adlc@adlc-toolkit` keeps the symlink install, and an `rm` of the `~/.claude/skills` and `~/.claude/agents` links (plus `~/bin/adlc` when it runs the clone) keeps the plugin. The `rm` removes the links, not the clone.

See [`tools/adlc/README.md`](tools/adlc/README.md) for the full check list.

### What the plugin runs and writes

This paragraph is for anyone reviewing what the plugin does to a machine, including the Claude directory's security scan. The plugin registers one hook, in [`hooks/hooks.json`](hooks/hooks.json). At session start Claude Code runs `sh "${CLAUDE_PLUGIN_ROOT}/scripts/session-start.sh"`. [`scripts/session-start.sh`](scripts/session-start.sh) is POSIX `sh`. It uses no network and no Python. It writes nothing until `CLAUDE_PLUGIN_ROOT` passes a check: the path must be absolute, must hold no newline, `..` or shell metacharacter, and must contain a `.claude-plugin/plugin.json` naming `adlc` and a `partials/` directory. Then it does three things:

1. **Pointer file.** It writes the plugin root, one line, to `~/.claude/adlc/plugin-root`. The write goes through a temp file and `mv`, and happens only when the content changed. Skill text that Claude Code did not substitute reads this file to find the plugin (the third arm of the ToolkitRoot line, see `.adlc/context/architecture.md`).
2. **Config scaffold.** It writes `~/.claude/adlc/config.yml` only when nothing exists at that path. The file sets `delegate: enabled: false`, so installing the plugin never turns delegation on. Its bytes are identical to the scaffold `install.sh` writes, and a test pins the two copies equal. That is why its comment says "scaffolded by install.sh" and suggests `./install.sh --with-delegation`. On the plugin route, ignore that line. The plugin does not ship the delegation CLIs, and `install.sh` run from the plugin's copy would link that copy into `~/.claude` and double the install. `adlc doctor` on the plugin route never prints `install.sh` as a fix: its `pyyaml` and `delegate-gate` checks print a pinned `pip install` and a config edit instead. To use delegation, install by the symlink route with `./install.sh --with-delegation`.
3. **PATH line.** When Claude Code provides `CLAUDE_ENV_FILE`, the session's environment file, the hook appends one marked line, `export PATH="$PATH:<plugin root>/scripts" # adlc-plugin-path`, and only once. The plugin's directory goes after your own PATH, so a `~/bin/adlc` you already have still wins. [`scripts/adlc`](scripts/adlc) is a POSIX shim that runs `python3 <plugin root>/tools/adlc/adlc.py`. That CLI uses only the Python standard library.

The hook writes nothing else. It writes nothing into the plugin cache, and it edits no shell rc file, no `settings.json` and no `CLAUDE.md`. Every path exits 0, nothing goes to stdout, and at most one `adlc:` line goes to stderr, so a hook problem never costs you the session. The skills themselves keep machine state where the symlink install keeps it, shared by both routes. That covers the id counters `~/.claude/.global-next-{req,bug,lesson}`, their lock directories, the reservations ledger `~/.claude/.adlc-own-reservations`, and the telemetry log `~/Library/Logs/adlc-skill-telemetry.log`. Their commands run through Claude Code's Bash tool under your permission settings.

### Loader behavior, and what is verified

The plugin's design rests on how Claude Code loads plugins. A claim marked **verified** was observed directly on a real install of **Claude Code 2.1.258** on 2026-10-28, using sandbox `HOME`s. Anything else is marked **unverified**, including behavior seen only in the shell Claude Code runs a skill's `!` lines in, which is a proxy for the Bash tool and not the same thing. The full record is [`.adlc/specs/REQ-669-claude-code-plugin-marketplace-install/verification.md`](.adlc/specs/REQ-669-claude-code-plugin-marketplace-install/verification.md).

| Claim | Status |
|---|---|
| `"skills": "./"` in `plugin.json` exposes all 17 root-level `<skill>/SKILL.md` directories | verified, 2.1.258 |
| With no `agents` field, the default `agents/` scan exposes every agent in `agents/` (19 when this was verified) | verified, 2.1.258 |
| `claude plugin validate . --strict` and `claude plugin validate .claude-plugin/plugin.json --strict` both pass. A `CLAUDE.md` at the plugin root fails the second, so the toolkit keeps its own at `.claude/CLAUDE.md`, which Claude Code loads as project instructions from a checkout | verified, 2.1.258 |
| An install copies the plugin to `~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/`, with no `.git`. Earlier versions stay on disk after `claude plugin update` | verified, 2.1.258, through a git marketplace (the clone-then-cache path a GitHub source takes). The two commands above against this GitHub repo are **unverified** until the first release check |
| `${CLAUDE_PLUGIN_ROOT}` is substituted in skill text: prose, fenced shell and `!` lines, before a `!` line runs. The `${CLAUDE_PLUGIN_ROOT:-…}` default form is **not** substituted | verified, 2.1.258 |
| `${CLAUDE_PLUGIN_ROOT}` is substituted in an agent body | **unverified** (needs a model turn) |
| A file read through the Read tool is not substituted | **unverified**. On 2.1.258 the install was seen not to rewrite files, but no Read tool call was made |
| `CLAUDE_PLUGIN_ROOT` is not set in the Bash tool's environment | **unverified**. On 2.1.258 it was empty in the shell that runs `!` lines; a model-issued Bash tool call was not made |
| The plugin's SessionStart hook runs and receives `CLAUDE_ENV_FILE` | verified, 2.1.258, at `claude -p` startup. Interactive sessions and the resume, clear and compact starts are **unverified** |
| The hook's PATH line reaches the Bash tool, so plain `adlc` resolves | **unverified**. On 2.1.258 it reached the shell that runs `!` lines; a model-issued Bash tool call was not made. Running `scripts/adlc` by path, as above, does not depend on it |
| A typed bare `/<skill>` reaches the plugin skill when nothing else owns that name | verified, 2.1.258, on a plugin-only `HOME`. The Skill tool given a bare name is **unverified**. Names Claude Code's own commands own were not measured, which is why this README prints `/adlc:<skill>` |
| Plugin agents are registered as `adlc:<name>`, and a bare or unknown name on the fork path silently becomes a generic agent | verified, 2.1.258 |
| The Agent tool's `subagent_type` and the Workflow tool's `agentType` take `adlc:<name>` | **unverified** (needs a model turn) |
| A local-path marketplace (`claude plugin marketplace add ./` from a clone) runs the plugin from the source directory, not the cache | verified, 2.1.258 |
| A Claude directory install goes through the claude.ai sync path that rejects a top-level `bin/` | **unverified**. The plugin ships no top-level `bin/`, so either answer works |

### Known limitations

- **Agent dispatch spelling.** Whether the Agent tool's `subagent_type` and the Workflow tool's `agentType` accept `adlc:<name>` has not been probed. The `/sprint` workflow engine prefixes agent names with `adlc:` on the plugin route, inferred from the agent registry. Every skill that dispatches an agent says to use the spelling the Agent tool lists and, when neither spelling is listed, to name the missing agent and run its checklist inline from the agent file. A wrong spelling does not fail loudly.
- **Skill names Claude Code also owns.** Skill text prints bare next steps such as "run `/validate`", and on a plugin-only machine a typed bare name reached the plugin skill in the probe. Three skill names are Claude Code's own as well. `/init` and `/status` are built-in commands, and `/review` is an alias of the bundled `code-review` skill. The Claude Code 2.1.258 binary resolves a bare name to an exact command-name match first, so on the plugin route a bare `/init` runs Claude Code's CLAUDE.md generator, not this toolkit's `/init` (read from the binary; a typed command was not measured). Wherever skill text tells you to run one of these three, it prints both spellings on the same line, such as "`/init` (`/adlc:init` on the plugin install)". On the plugin route, type the `/adlc:` spelling. The `tools/lint-skills` `builtin-collision` check fails a bare instruction for any of the three, so the text stays that way. Which command a bare `/review` reaches on the plugin route depends on Claude Code's command order and is **unverified**. The other skill names are not Claude Code commands, and their bare spelling works on both routes.
- **PyYAML.** The ADLC config is parsed with PyYAML, which a fresh Mac's system `python3` lacks. On a plugin-only machine that is not a failure for the setup the plugin leaves you with: when there is no delegate venv and no project `.adlc/config.yml`, and the machine config is byte for byte the delegation-off scaffold the hook writes, the doctor's `pyyaml` check SKIPs, because read without PyYAML that file sets nothing. A project config or an edited machine config makes the check live, and on such a `python3` it then FAILs. The printed fix is a pinned `pip install --user` for that interpreter. Until it is installed, a `forge.provider` written in a config is not read, and the provider comes from the origin URL instead.
- **A disabled plugin still counts.** The doctor reads `~/.claude/plugins/installed_plugins.json` and the plugin cache, not `enabledPlugins` in `~/.claude/settings.json`. A plugin disabled there still counts as installed, so `doubled-install` can report a doubling that Claude Code is not loading.
- **Both routes at once.** With the symlink install and the plugin both active, bare `/spec` reaches the symlink copy and `/adlc:spec` the plugin, per the Claude Code skills docs (**unverified**: not measured on a doubled machine). The `doubled-install` check above reports it, with a fix for each way out.
- **Delegation** is not part of the plugin route (see the config scaffold above).

## What's Included

### Skills

| Skill | Description |
|-------|-------------|
| `/init` | Bootstrap `.adlc/` structure in a new repo |
| `/spec` | Write requirement specs from feature requests. Pass `--intake` (or a source file path, or over 25 lines of input) to run **intake** on unstructured material — a transcript, meeting notes, a ticket dump — producing a draft REQ plus an explicit gap list naming what the source does not answer (REQ-594). Triages every request into the **lite** or **full** lane and records why; `--lite` / `--full` force it (REQ-652) |
| `/architect` | Design architecture and break requirements into tasks |
| `/validate` | Validate any ADLC phase output before advancing |
| `/proceed` | End-to-end pipeline: validate → architect → implement → reflect → review → PR → wrapup. Opens a draft PR early and trial-merge-gates the merge to enforce ordering (REQ-483). On a **lite** REQ it skips validation, architecture and tasks, reviews with one `lite-reviewer` pass, and runs a mechanical lane check of the diff that escalates to the full lane when the change crosses a line; `--full` escalates by hand (REQ-652) |
| `/sprint` | Parallel pipeline orchestrator — launch multiple `/proceed` sessions across REQs. Has an exec engine (`--exec`, a program that runs one headless harness per REQ and merges only after an operator approves), a workflow engine (`--workflow`, the deterministic `adlc-sprint` Dynamic Workflows script that restores per-REQ fan-out while keeping cross-REQ concurrency) with the legacy background-runner engine as an always-available fallback. The workflow engine runs lite-lane REQs on the full lane and logs that it did |
| `/reflect` | Post-implementation self-review before formal review |
| `/review` | Multi-agent code review (correctness, quality, architecture, tests, security) |
| `/adversary` | Adversarial review of any artifact (spec, plan, diff/PR, README, or prose claim) — assumes it is wrong and tries to prove it, then reports only findings that survive self-refutation. Read-only; hunts omissions, not just bugs in what was written |
| `/canary` | Canary deployment with smoke tests — deploy zero-traffic revision and promote on success |
| `/wrapup` | Close out a feature — commit, merge, deploy, update artifacts |
| `/bugfix` | Streamlined bug fix workflow. With `bugfix.regression_test: required` in `.adlc/config.yml` it writes a regression test that cites the bug id and watches it fail before writing the fix, records the test (or a waiver) in the bug report, and runs `adlc regression-check` on the bug before merging. An absent key means `off` (REQ-691) |
| `/status` | Show current state of all ADLC work, including each REQ's lane and any escalations |
| `/manifest` | Remote-derived view of all in-flight ADLC work — open PRs + pushed `feat/REQ-*` branches, with advisory component/domain + file-footprint overlap and a deterministic merge order (REQ-483) |
| `/analyze` | Codebase health audit |
| `/optimize` | API cost & performance scanner |
| `/template-drift` | Detect drift between the copies `/init` vendored into a project's `.adlc/` (templates, partials, agent checklists, ETHOS, workflow runtime) and the canonical toolkit copies. On the plugin route it names the plugin version it compares against (`adlc plugin <version>`) |

On the plugin route each skill is `/adlc:<skill>`.

### Templates

- `requirement-template.md` — Requirement spec template
- `task-template.md` — Technical task template
- `bug-template.md` — Bug report template
- `assumption-template.md` — Validated-assumption knowledge entry
- `lesson-template.md` — Lesson-learned knowledge entry
- `taxonomy-template.md` — Tag/taxonomy reference for retrieval tagging

See [`templates/`](templates/) for the authoritative set (also includes the non-`.md` `config-template.yml`, and `permissions.yml` and `hooks.yml`, the semantic allowlist and hook set `adlc harness render` turns into each harness's project settings).

### Presets

The toolkit is stack-agnostic at the core, with optional preset configs for common stacks (iOS+Firebase+Cloud Run, etc.). Each preset is a stack-shaped starter config that seeds `.adlc/config.yml`. See [`presets/`](presets/) for the current list.

### Workflows

Deterministic Dynamic-Workflow scripts + the JSON-Schema literals they validate agent output against. See [`workflows/`](workflows/README.md). They are read from the installed toolkit on either route and vendored into a consumer's `.adlc/workflows/` by `/init`, with the same two-level path resolution as `templates/` and `partials/`.

### Tools

Standalone command-line utilities (not skills). See:

- [`tools/adlc/`](tools/adlc/README.md) — the `adlc` umbrella CLI. Its first subcommand, `adlc doctor`, is a read-only health check that diagnoses every install dependency and prints a copy-pasteable fix for each failure. On the plugin route the SessionStart hook puts [`scripts/adlc`](scripts/adlc) on the session's PATH; on the symlink route the root [`install.sh`](#symlink-install) writes `~/bin/adlc`.
- [`tools/delegate/`](tools/delegate/README.md) — provider-agnostic delegation CLIs (`adlc-read`, `adlc-write`, `extract-chat`) for offloading token-heavy I/O. **Off by default.** Symlink route only: opt in with `./install.sh --with-delegation`.
- [`tools/dataset/`](tools/dataset/README.md) — Dataset export. A maintainer tool that exports this repo's own `.adlc/` artifacts, scrubbed, as a Hugging Face dataset. Publishing is a separate step the maintainer runs after reading the export's report.
- [`tools/launch/`](tools/launch/README.md) — Launch tools. Maintainer tools for the quickstart's end-to-end test, the demo recording, the launch checklist and the adoption snapshot. Nothing an install runs calls them.

## How it works

The toolkit is split into two layers:

1. **The toolkit** (this repo) — generic skills, agents, and templates that work for any stack. It reaches Claude Code by one of two routes: the plugin, a pinned copy under `~/.claude/plugins/cache/`, or the symlink install, this clone linked at `~/.claude/skills/`. Either way every Claude Code session on the machine sees it. One skill text serves both routes: a skill finds the toolkit's own files through one variable, `$ADLC_TOOLKIT_ROOT`, set by a canonical line at the top of each shell block.
2. **Per-project `.adlc/` directory** — lives in each code repo. Holds the project's specs, architecture, conventions, and a `config.yml` that declares the project's stack, deploy targets, and repo layout. **All project-specific values live here**, never in the toolkit.

Skills read `.adlc/config.yml` at runtime to resolve project-specific things (GCP project IDs, iOS device names, Cloud Run service names, etc.) — nothing is hardcoded in the skills themselves.

## Setup

### Initialize a project

In any code repo:

```bash
claude
> /adlc:init        # plugin route; /init on the symlink route
```

This bootstraps the `.adlc/` directory with project-specific context, specs, and copies of the templates, partials and workflow engine.

### Configure for your stack

Pick a preset that matches your stack and copy it to `.adlc/config.yml`. The presets live in the installed toolkit, whose root depends on the route:

```bash
ADLC_TOOLKIT_ROOT="$(cat ~/.claude/adlc/plugin-root)"   # plugin route, after a session has started
# ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"              # symlink route
ls "$ADLC_TOOLKIT_ROOT/presets/"
cp "$ADLC_TOOLKIT_ROOT/presets/ios-firebase-cloudrun.yml" .adlc/config.yml
$EDITOR .adlc/config.yml  # replace every <placeholder> with a real value
```

[`presets/README.md`](presets/README.md) has the one-line resolver that works on both routes. If no preset matches, copy the bare template instead and fill it out from scratch:

```bash
cp "$ADLC_TOOLKIT_ROOT/templates/config-template.yml" .adlc/config.yml
```

Single-repo projects without a backend can leave the file absent — every skill falls back to legacy single-repo behavior in that case.

## Workflow

```
/spec → /validate → /architect → /validate → implement → /reflect → /review → merge → /wrapup
```

For bugs: `/bugfix` (report → analyze → fix → verify → ship)

For multi-REQ batches: `/sprint` (parallel `/proceed` runners)

On the plugin route, prefix each with `adlc:` (`/adlc:spec`, `/adlc:proceed`, …).

## Project Structure

After `/init`, each code repo will have:

```
.adlc/
  config.yml         # Project's stack, deploy config, and (optional) sibling repo layout
  context/           # Project-specific architecture, conventions, overview
  specs/             # Requirement docs, architecture docs, tasks
  knowledge/         # Assumptions validated, lessons learned
  templates/         # Copies of templates (from this toolkit)
  partials/          # Copies of the shared shell partials (from this toolkit)
  workflows/         # Copies of Dynamic Workflow scripts + schemas (from this toolkit)
```

The toolkit repo contains the **process** (skills + templates). Each code repo contains the **artifacts** (specs, architecture, knowledge).

## Cross-Repo REQs

Some features span multiple repos (e.g., a feature that touches a backend API, a web frontend, and a mobile app at the same time). The toolkit supports these via the optional `repos:` block in `.adlc/config.yml`.

### Key concept: "primary" is per-REQ

There is no fixed "primary repo." Whichever repo you invoke `/proceed` (or `/bugfix`) from becomes the primary for that REQ — it holds the spec, tasks, and `pipeline-state.json` for that work. A different REQ that originates in a sibling repo makes that sibling the primary. Every repo that may originate REQs gets its own `.adlc/` structure and its own `config.yml`; the configs are **mirror images** of each other (each repo marks itself `primary: true` and lists the others as siblings).

### config.yml shape

```yaml
repos:
  api:
    primary: true       # only in this repo's config
  infrastructure:
    path: ../infrastructure
  app:
    path: ../app
  web:
    path: ../web

merge_order:            # default Phase 8 merge sequence
  - infrastructure
  - api
  - app
  - web

services:               # consumed by /canary, keyed by repo id
  api:
    cloud_run_service: api
    region: us-central1
    image_path: us-central1-docker.pkg.dev/<gcp-project>/api/api
  # (infrastructure has no service entry — it deploys via Terraform)
```

See [`templates/config-template.yml`](templates/config-template.yml) for the full annotated template (including `project:`, `stack:`, `gcp:`, and `ios:` sections).

### What changes when cross-repo is configured

- `/proceed` creates a worktree in every touched sibling, routes tasks by `repo:` frontmatter, opens one PR per repo, and merges in `merge_order`
- `/architect` requires a `repo:` field on every task it generates
- `/validate` checks that `repo:` values resolve to configured repo ids and that task files stay in their declared repo
- `/wrapup` walks `mergeOrder` to land PRs in order and cleans up worktrees across every touched repo
- `/canary` resolves service metadata from `services:` instead of a hardcoded table
- `/status` reports cross-repo activity (REQs originating elsewhere that touch this repo)
- `/sprint` delegates cross-repo mechanics to each `/proceed`; one sprint still originates all REQs from the invoking repo
- `/bugfix` supports cross-repo bugs via `repo:` or `touched_repos:` on the bug frontmatter

### Single-repo mode (default)

If no `config.yml` exists or it has only a single `repos:` entry, every skill falls back to legacy single-repo behavior. Existing projects are unaffected until they opt in by creating `config.yml`.

## Stack support

The toolkit's workflow is stack-agnostic. Skills that need to do stack-specific things (deploy a Cloud Run service, push a build to an iOS device, etc.) read `.adlc/config.yml` to learn what your stack is and what concrete values to use.

| Capability | Where the skill checks | What you fill in |
|---|---|---|
| Integration branch (`/proceed`, `/sprint`, `/bugfix`, `/wrapup`, `/template-drift`) | `branches.integration` | the branch feature branches are cut from and PRs target — `dev`, `staging`, `main`, … |
| Deploy confirmation (`/bugfix`, `/wrapup`) | `stack.backends` includes `cloud-run` | `gcp.staging_project`, `gcp.production_project` |
| Canary deploys (`/canary`) | `services:` block | service name, region, image path per repo |
| iOS device deploys (`/bugfix`, `/wrapup`) | `stack.frontends` includes `ios` | `ios.deploy_targets`, `ios.deploy_command` |
| Convention checking (`/review`, `/reflect`) | `.adlc/context/conventions.md` | declare your project's naming, logging, and API conventions |
| Lite-lane limits (`/proceed`, `/spec`) | `lanes.lite` | `max_files`; globs added to the default `blocked_paths` and `count_exclude`; and a `deploy_units` glob → unit map, for the lane check (`partials/lane-check.md`) |
| Regression tests (`/bugfix`, `adlc regression-check`) | `bugfix.regression_test` | `required` or `off`; an absent key means `off`, so a project that never sets it keeps today's `/bugfix`. With `required`, every fix gets a test that fails without it and passes with it, or a recorded waiver, and `adlc regression-check check` (which a CI job can run) confirms that every resolved bug still has its test (`partials/regression-check.md`) |

`branches.integration` is optional. When it is declared, `/proceed` step 4 takes it as the integration branch outright; when it is absent, the skills detect the branch model as before — a declared `gcp.staging_project`, a `verify-head-ref` workflow, or staging-first wording in `CLAUDE.md` means `staging`, otherwise `main`. Set it whenever that detection would pick the wrong branch, e.g. a `dev` → `staging` → `main` promotion pipeline, where feature work integrates into `dev` although a staging project is declared. Each repo of a cross-repo project resolves its own branch from its own config, and the fetched remote confirms it (BUG-312). A detected branch that the repo's `origin` does not have gives way to `origin`'s default branch, and the run says so. A declared one that `origin` does not have stops `/proceed` Step 0 before any worktree is made. Repos without the key behave as before, except that a detected branch must exist on `origin`.

If you want to add support for a new stack (e.g., AWS Lambda backends, Android device deploys), edit the relevant skill to handle the new `stack.*` value and document it in [`templates/config-template.yml`](templates/config-template.yml). PRs welcome.

## Updating

**Plugin route.** A new version reaches you when a release is tagged and you update:

```bash
claude plugin marketplace update adlc-toolkit
claude plugin update adlc@adlc-toolkit
```

Restart Claude Code to load it. The steps behind a release are in [`RELEASING.md`](RELEASING.md).

**Symlink route.** Pull the clone. This command works only on the symlink route, where `~/.claude/skills` is a link to the clone:

```bash
git -C "$(readlink ~/.claude/skills)" pull
```

Since `~/.claude/skills` is a symlink, changes are picked up immediately.

On either route, the copies `/init` vendored into each project's `.adlc/` do not update themselves. Run `/template-drift` (`/adlc:template-drift` on the plugin route) in a project to see which are stale, and re-run `/init` (`/adlc:init` on the plugin install) to refresh them.

## Contributing and live install

This is published as a generic toolkit you can fork or contribute back to. Patches that add presets, support new stacks, or sharpen workflows for stacks already supported are all welcome.

Contributors and the maintainer run the toolkit from a git clone with a **symlink-based live install**. There is one clone on disk, exposed to Claude Code at `~/.claude/skills/` through an absolute-path symlink. There is no separate installed copy and no sync step: edits you commit to the clone are visible to every Claude Code session on the machine at once. Skills keep their bare names (`/spec`, not `/adlc:spec`). If the plugin is installed too, uninstall it first (`claude plugin uninstall adlc@adlc-toolkit`), or `adlc doctor` will report a doubled install.

### Symlink install

```bash
git clone https://github.com/atelier-fashion/adlc-toolkit.git   # or your fork
cd adlc-toolkit && ./install.sh
```

`install.sh` is idempotent and repair-capable: it symlinks `~/.claude/skills` and `~/.claude/agents` to this clone, builds a skills-only view of the clone and mounts it at `~/.agents/skills` for the other agent harnesses (below), puts the `adlc` CLI on your PATH (`~/bin/adlc`), scaffolds `~/.claude/adlc/config.yml` (delegation **off** by default), and finishes by running `adlc doctor`. Run it again any time — a healthy machine reports zero actions; a broken one is repaired. Moved the clone? `./install.sh --repair` re-stamps everything to the new location, the view links included.

```bash
adlc doctor                          # full health check
adlc doctor --checks forge           # just one check (skills use this as a pre-flight)
adlc harness detect                  # which agent harnesses are installed, and mounted
```

### Other agent harnesses: `~/.agents/skills`

Copilot CLI, Codex and Gemini CLI read user-level skills from `~/.agents/skills`. `install.sh` mounts a **skills-only view** of the clone there: a directory under `~/.claude/adlc/skills-view/` holding one link per directory that has a `SKILL.md`, so those harnesses never see `tools/`, `partials/`, `templates/` or `.adlc/`. Claude Code's own mount, `~/.claude/skills`, stays a link to the whole clone.

- An edit to an existing skill reaches every harness at once, as it always has. A skill directory you **add or remove** reaches these harnesses at the next `./install.sh` run; `adlc doctor`'s `skills-view` check says when the view is behind.
- If `~/.agents/skills` is absent, it becomes a link to the view. If it is already a directory of your own, `install.sh` adds one link per toolkit skill inside it and touches nothing else: a skill name you already use there is skipped and reported, never overwritten. `--dry-run` names what it found and what it would do.
- `adlc harness detect` (`--json` for scripts) prints, for each known harness, whether its binary is on `PATH`, the version it reports, and whether its skills directory reaches this toolkit. Nothing about discovery on the non-Claude harnesses has been verified yet; the mount is the structural half of that.
- The skill **text** is written for every harness (REQ-666): the argument is described in prose rather than as `$ARGUMENTS`, context loads through one fence the model runs first, every agent dispatch says what to do on a harness without subagents (run the checklist inline from the project's `.adlc/agents/`, which `/init` vendors), and no skill names a harness home path. What is lost until the per-harness adapters ship:

  | On a non-Claude harness | Effect |
  |---|---|
  | the ETHOS `!` line | shown as literal text; the model may run its command or skip it, so the ethos can be missing from the skill's context |
  | agent dispatch | runs inline, one checklist at a time, where the harness has no subagents |
  | the plugin route's `adlc:` names | not applicable on this mount: the skills view has no namespace. The plugin installs below are a separate route, and their naming is unverified |

### Install as a plugin on other harnesses (alternative)

This is an alternative for harnesses other than Claude Code. On Claude Code, use the [plugin route](#install) or the symlink install above.

The `~/.agents/skills` mount follows the clone, so a harness lists every commit at once. Copilot CLI can instead list the toolkit at a tag you choose, through its own manifest, [`.github/plugin/plugin.json`](.github/plugin/plugin.json). It points at the same skill directories as the Claude Code plugin, so nothing moves. Use a tag cut after that manifest landed: `v5.4.0` and older have none.

It is a **catalog mount**, not a third install route. It pins what the harness lists, and a skill's shell still needs a Claude Code install route on the same machine. So the pin covers the skill text only: the partials, engines and `adlc` CLI a skill runs are whatever that route has installed, at its version. A tag can also be moved, so note `git -C adlc-toolkit rev-parse HEAD` if you need the exact commit. The vendor does not document `CLAUDE_PLUGIN_ROOT` for a skill's shell, so a skill finds ToolkitRoot through `~/.claude/skills` or `~/.claude/adlc/plugin-root`.

Every claim below about Copilot CLI and Gemini CLI is **unverified**. Nothing here has run on a real install: `.adlc/research/harness-probes/` holds no `gemini.json` probe result, and `copilot.json` measures Copilot's permissions and hooks, not a plugin install. Each subsection names the vendor docs its claims come from, read on 2026-10-30. The full record is [`.adlc/specs/REQ-665-plugin-manifests-alternative-install/verification.md`](.adlc/specs/REQ-665-plugin-manifests-alternative-install/verification.md).

#### Copilot CLI (pinned plugin)

**Unverified.** Source: the [Copilot CLI plugin reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference). The probe result, `copilot.json` (Copilot CLI 1.0.119), measures permissions and hooks, not this install, so no claim below comes from it.

- **Install.** Clone at a tag, then install the clone by path. Copilot's lookup order reaches `.github/plugin/plugin.json` before `.claude-plugin/plugin.json`. Whether this install copies the clone or reads it in place is undocumented, so keep the clone at the tag.

  ```bash
  git clone --branch <tag> https://github.com/atelier-fashion/adlc-toolkit
  copilot plugin install ./adlc-toolkit
  ```

- **What loads.** The skills, through `"skills": "./"`. How a plugin's skill is named when you invoke it, and what happens when that name is also a built-in command, is **unverified**.
- **What does not load.** Agents: `"agents": []` switches off the default `agents/` scan, because the toolkit's agents are in Claude Code's format. Copilot gets its agents from `adlc harness install --harness copilot`, which is separate from this plugin (see [Copilot CLI](#copilot-cli)). Hooks: `"hooks": {}` keeps Claude Code's `hooks/hooks.json` out, and Copilot's hook render is `.github/hooks/adlc.json`, which `/init --harness copilot` writes into a project. Neither is bundled in the plugin manifest. MCP: the toolkit ships no server. The runtime: this install pins what Copilot lists but does not replace a Claude Code install route on a machine that runs the skills, because a skill resolves ToolkitRoot, the installed engines and the `adlc` CLI through it.
- **Coexistence.** Copilot resolves skills first-found-wins, with `~/.agents/skills` ahead of plugin skills, so the mount **wins**: a same-named plugin skill is silently ignored, and the pin has no effect while the mount exists. `install.sh` creates that mount; the Claude Code plugin route does not.
- **Update.** Check out the new tag and install again. The vendor doc does not describe updating a direct local-path install:

  ```bash
  git -C adlc-toolkit fetch --tags
  git -C adlc-toolkit checkout <new-tag>
  copilot plugin install ./adlc-toolkit
  ```

- **Trade-off.** A pinned copy is reproducible and changes only when you update it, and can therefore be behind the clone; the live clone shows every commit instantly and cannot be pinned.

#### Gemini CLI

No manifest ships for Gemini CLI: there is no `gemini-extension.json`. Gemini CLI uses the `~/.agents/skills` mount above.

**Unverified.** Source: the [extension reference](https://geminicli.com/docs/extensions/reference) and `packages/cli/src/config/extension-manager.ts` on `main`. No probe result: `gemini.json` does not exist. Why no manifest ships:

- Gemini CLI loads an extension's skills only from `<extension>/skills`, and its manifest has no skills key, so a manifest at the clone root would need a root `skills/` directory.
- A root `skills/` would double the Claude Code plugin's catalog, because Claude Code scans it in addition to the manifest's `skills` key.
- A root `skills/` of symlinks would not survive an install. Install copies with `fs.promises.cp`, which rewrites a relative symlink to an absolute path into the source. The copy then dangles once a git install's temporary clone is gone, and after a local-path install it still reads the clone, which is no pin. The rewrite is **verified** on Node 26.7.0; the install itself is not.
- `agents/` and `hooks/hooks.json` are read from fixed locations, with no opt-out short of disabling the extension, so a clone-root extension would feed Gemini CLI Claude-format agents and Claude Code's hook.

A pinned install would need an artifact with real copies under `skills/`, such as a generated release branch, and none is published. geminicli.com also says Gemini CLI was replaced by Antigravity CLI for unpaid and Google One users on 2026-06-18.

### The `/sprint` exec engine

`/sprint --exec REQ-a REQ-b` runs each REQ in a headless harness and keeps every one-way move
out of the model's hands. The orchestrator is a program, `adlc sprint-exec`, so a plain shell
can do all of it:

```sh
adlc sprint-exec run REQ-a REQ-b      # foreground: pre-flight, launch, supervise; its stdout is the dashboard
adlc sprint-exec status               # the dashboard, without tokens
adlc sprint-exec approve REQ-a --token <token>
adlc sprint-exec reject REQ-b "not this sprint"
echo '<token>' | adlc sprint-exec answer REQ-c "use the second option"    # the token on stdin; an option such as --channel goes before the REQ id
adlc sprint-exec abort REQ-d
adlc sprint-exec resume               # a new supervisor, with fresh tokens
```

The model runs Phases 0 to 7 and stops at the merge gate. On approval the orchestrator verifies
the PR is the one the dashboard showed, trial-merges in a detached worktree of its own, flips
the PR to ready if a session left it a draft (a forge refuses to merge one), merges pinned to
the recorded head, runs the declared deploy, resumes the harness session once for
lesson drafting, pushes the session's close-out commit and opens, gates and merges the chore
PR, and cleans up. Three adapters ship: `claude`, the
default; `codex` (`--harness codex`), the first stage of REQ-662, described in "Codex CLI
under `/sprint --exec`" below; and `copilot` (`--harness copilot`), its second stage, described
in "Copilot CLI under `/sprint --exec`" below. Antigravity CLI is a later stage of REQ-662: its
adapter has no exec block yet, and the engine refuses it by name. A GitHub repo only: `--exec`
on Azure DevOps is refused until a merge can be pinned there.

**A blocked run has two ways out.** Its dashboard row prints both: `answer` relaunches it with
your reply, and `abort` drops it. `abort` on a blocked run ends it `failed` and leaves the
branch, the PR and the working copy for a person. It signals nothing, makes no forge call and
makes no one-way move, and an approval recorded before the run blocked is never executed. On a
running or stalled run `abort` kills the harness first, then ends the run the same way. It
prints one line naming the REQ, who aborted it, the working copy, the branch and the PR. Look
at that branch and PR: a new `/sprint --exec` run of the REQ reuses the working copy and the
branch. A run at the merge gate is ended with `reject`, and `abort` refuses it, saying so. In
the run-outcome log a rejected run reads `rejected`, and an aborted one reads `failed` with
the reason `aborted`.

**`answer` takes a one-time token (REQ-720).** When a run blocks, the supervisor prints its row
on the dashboard with an `answer it:` line of the form
`echo '<token>' | adlc sprint-exec answer --channel skill 'REQ-c' '<reply>'`. The token reaches
the client on its standard input and never as an argument, so the line, typed into a shell,
puts the token in no process's argument list. `echo` is a builtin of `sh`, `bash`, `zsh`,
`dash`, `ksh`, `csh` and `tcsh`, under which the form was measured on macOS by feeding the line
to each of the seven; neither harness's skill channel has run it. A shell whose `echo` is an
external program would show the token for as long as that `echo` runs. `status` prints the
same line with `<token>`. Run in a terminal without the `echo` pipe, `answer` prompts for the
token and echoes nothing as you type it. A missing, wrong, spent or replaced token is refused,
the run stays `blocked`, and its row counts the refusals since it blocked. Given `--token`,
`answer` sends nothing and exits 2. `reissue` prints a fresh token on the dashboard, and
`resume` prints one for every blocked run it takes over. Each accepted `answer` is recorded in
the run record with who answered, the channel and the caller's pid. `reject` and `abort` take
no token. The change takes effect for a run when its supervisor is restarted: a supervisor
started before the upgrade holds no answer token, and the new client sends it no `answer`,
telling you to stop that supervisor and run `adlc sprint-exec resume`.

**The supervisor names the caller by the kernel's pid (REQ-720).** For every dispatched
operation the supervisor uses the pid the kernel reports for the connection, never the one the
request claims. When the kernel reports none, every operation but `ping` is refused with one
line naming `dispatch_unverified_peer`, and nothing changes; `abort`'s refusal says to stop the
supervisor and run `abort` again, which with no supervisor acts in your own process. Before
`run` or `resume` holds anything, the supervisor connects to its own socket and requires the
kernel to report its own pid, or it does not start. The peer-pid read was measured on macOS
only, from a plain shell and between two separate commands of a Claude Code session. Nothing
has been run on Linux or in a Codex launch. A supervisor whose clients are in another pid
namespace refuses every dispatched operation; the self-check reads a peer in the supervisor's
own namespace and cannot see that case. `reject` and `abort` still work with the supervisor
stopped.

**What the fence runner answers.** A fence's own exit status is passed through. Exit 3 with
one `opaque_entry_refused:` line is a refusal. Three more statuses mean nothing ran and the
session can put it right: 65 with one `fence_run_bad_value:` line is a value to correct, 69
with one `fence_run_sandboxed:` line is a call to run again as a command of its own, and 75
with one `fence_run_unverified:` line means the forge could not be read to check a PR number,
so the session runs the line once more and then reports it as a blocker. **A PR number is held
to the caller's PR:** the open, same-repository PR whose head is the branch checked out where
the runner was called. Before a fence that takes a PR number runs, the runner reads that number
once through the forge adapter, which the mock forge also answers. Any other PR, or a number
the forge does not know, is 65. With no branch checked out, or under an exec run with a branch
that is not the run's own, it is 3, before any read.

**The lane check's fetch, and Phase 7's diff and CI.** The lane check fence fetches the
integration branch and the REQ's branch each to its `refs/remotes/origin/<name>`, so on a
`--single-branch` clone it reaches the lane check's verdict instead of erroring, which used to
escalate an unattended lite run. Phase 7 reads the PR's diff from the local repository, the
three-dot diff from the fetched integration branch to `HEAD`, and its CI with the forge
adapter's `adlc_forge_pr_checks`, which the mock forge answers too. A `pending` verdict is read
again every `proceed.ci.interval_s` seconds (30 by default, 60 at most), at most
`proceed.ci.max_reads` times in all (20 by default). A first `none` is read once more, since the
forge may not have registered the checks for the push yet, and only a second `none` means no CI
checks. A wait that ends still `pending` or still `fail`, or a forge error on two reads in a
row, is never reported green and never leaves Phase 7: a solo run asks you, and an unattended
run reports `blocked` with a `ci-pending`, `ci-failed` or `ci-unread` blocker naming the checks
or the error.

What follows in this section is the engine and its Claude adapter. The approval protocol and
the gates hold on every harness. What changes per harness is the adapter's `exec:` block in
`harness/<name>.yml`, and with it what the allow and deny rules leave open: the residuals
below are Claude's, and the Codex and Copilot sections list their own.

Keys, all under `sprint.exec` in `.adlc/config.yml` and read once at launch:
`child_gh_token` (the **name** of a variable holding a token without `contents: write`),
`stall_minutes` (20), `require_branch_protection` (true), `auto_rebase_max_attempts` (1),
`deploy` (`{target, command}`), `harness_flags`, and `allow_extra` (argv lists of further routine
entries, each refused if it wraps a deny or shares a command base with one, such as `git push`). Without a scoped token, launch needs
`--shared-credentials`. Against an unprotected branch it needs `--allow-unprotected`.

The model's file tools write only inside the run's working copies (and a close-out's added
spec directory) and read only those plus the toolkit: each is a path-scoped rule, never a bare
`Write` or `Read`, which reached every path and let a model rewrite the toolkit the orchestrator
sources at approve (BUG-265). Claude's own path check keeps shell reads and writes inside the
same directories.

**What this does not stop.** The allow and deny lists are defense in depth, not the gate. The
gates are the approval ledger, the pinned merge, the detached-worktree trial merge and rebase,
the local diff gates, the child credentials, branch protection and the exit checks. These
residuals stand, and `harness/claude.yml` declares them too:

- **Fences.** No allow can admit a fence that sources a partial: Claude refuses `.` and
  `source` whatever the allow says (REQ-682). So under `--exec` every toolkit fence runs through
  one executable, `<ToolkitRoot>/tools/adlc/fence-run`, admitted by its absolute path and by
  nothing broader. It runs only fences it reads from the toolkit install, binds every value as
  data, and resolves every partial from the install, so **a consumer's vendored
  `.adlc/partials/` do not run under `--exec`**. The code it runs is still opaque to the
  permission check: a CI audit of each fence's reach (`tools/adlc/tests/test_exec_reach.py`),
  not the allowlist, keeps a deny-tier command out of it. Toolkit skills and agents are not
  loaded under the engine's isolation flags either, so they reach an exec model only through
  `fence-run show`, and an agent's checklist runs inline. Whether that one allow is a boundary
  on a given harness is what `adlc harness probe`'s `fence-vs-allowlist` measures in its
  `runner-prefix` variant (REQ-707). A stub runner gets one absolute-path allow; it must run,
  and eleven controls (a sibling path, an env prefix, `$(…)`, a backtick, a redirect, `;`,
  `&&`, `||`, `|`, `&` and a newline) must not carry anything past it. REQ-662 gates every
  other harness's exec adapter on it.
- **Wrappers and runners.** A command wrapped in `sh -c`, `env`, `xargs`, `python -c`, `npx`,
  `npm run` or `find -exec` is not seen by a prefix rule.
- **`gh api`** reaches merge and ref-update endpoints without a `gh pr merge` prefix.
- **Flag positions and equivalents.** `gh -R <repo> pr merge` does not match, and a semantic
  equivalent of a denied move under another spelling is not denied.
- **Azure DevOps flag routes**, narrowed for the `partials/forge.sh` wrappers only.
- **Direct pushes.** Nothing local fully stops `git push origin HEAD:<integration branch>`.
  Branch protection does, which is why pre-flight refuses without it, and the first-parent exit
  check reports one that got through.
- **Credentials.** `SSH_AUTH_SOCK` and `GIT_SSH_COMMAND` give a child a push credential whatever
  its forge token is. The controls are branch protection and the exit checks.
- **Merge bots.** A bot on the forge that merges on a label or a comment is reachable by anything
  that can write one.
- **Same-user processes.** A process that escapes the sweep and reads the operator's terminal, or
  the session transcript when `/sprint` carries the dashboard, can read a token, an approve token
  or an answer token. Approval and answers are held by supervisor-side tokens, not by file
  permissions: anything on disk in a run directory is writable by the same user, so the digests
  are in memory only. An escapee can signal the supervisor to stop, start its own with `resume`,
  which prints fresh tokens to whoever runs it, and read them there. `decidedBy`, `channel` and
  `callerPid` are recorded in the ledger on every decision, `abortedBy`, `abortedPid` and
  `abortedChannel` in the run record on every `abort`, and `answeredBy`, `channel` and
  `callerPid` on every accepted `answer`, as evidence. An `answer`'s `channel` is the value its
  client sent: the dashboard's line passes `--channel skill`, so a plain-shell `answer` run from
  that line is recorded as `skill`. The Codex section's declared residuals state what the
  answer token closes and the four limits, (a) to (d), that stand for both tokens on every
  harness.
- **Skills stay discoverable.** A `claude -p` session can still find `/wrapup` and `/sprint` through
  ordinary skill loading, even though the delivered prompts name neither's merge steps.
- **A harness without `capabilities.deny`** gets no deny flags at all.

**Verified, and not.** `.adlc/research/harness-probes/claude-exec-manual.md` records what a
logged-out `claude` 2.1.258 shows. Owed to a logged-in run: that `--allowedTools` holds in an
untrusted workspace, that a deny beats a matching allow, whether a multi-statement fence matches
any entry, and a `--resume` that continues a real conversation. A miss shows as a `denied` halt,
not silently.

### Harness adapters: one allowlist and one hook set, rendered per harness

Three things the toolkit depends on have no cross-harness standard: agent definitions, command allowlists and hooks. Each now has one semantic source, rendered per harness through a data file, `harness/<name>.yml` (REQ-657). `/init` renders a project's layer with `adlc harness render`, never by copying a static file:

| Source | What it holds | What `claude` renders it into |
|---|---|---|
| `templates/permissions.yml` | the **routine** tier (what may be pre-approved) and the **deny** tier (the one-way moves: force-push, `gh pr merge`, `rm -rf`, deploys, `terraform`) | `.claude/settings.json` `allow`, and `ask` for the deny tier, so a person confirms each one-way move |
| `templates/hooks.yml` | `ethos-inject` (prints `.adlc/ETHOS.md` at session start and after compaction) and `session-record` (writes the gitignored session sidecar `.adlc/.session/<id>`, which `/wrapup` reads first when it finds the session transcript, then flattens with `extract-chat --format <harness>`) | the `hooks` block of `.claude/settings.json`, which Copilot CLI also reads |
| `agents/*.md` | the agent checklists | stamped in place (`model:`); copy harnesses get rendered copies |
| `templates/instructions/` | `AGENTS.md`, the instruction file every harness reads | `CLAUDE.md` gains an `@AGENTS.md` import and keeps its own lines |

The `claude`, `copilot`, `codex` and `antigravity` adapters ship; Gemini CLI has none. What a harness cannot express is reported, never silently widened: `allowlist-fidelity` lists every entry per harness, and an adapter has to accept each gap in writing. On Claude Code, the partial-sourcing fence is not pre-approved in a committed file, and the allowlist applies only in a trusted workspace. The allowlist is a convenience for the routine tier, not a gate: the structural gates are the orchestrator's (`tools/lint-skills/README.md`, "Declared residuals"). `adlc harness render --check` and the `render-parity` lint keep the committed renders equal to what the renderer writes; `/template-drift` reports a project whose rendered settings are behind as `harness-config` drift.

### Copilot CLI

The adapter is `harness/copilot.yml` (REQ-656). Its `deny_under_allow` records, and every Copilot CLI result in this section, come from `adlc harness probe copilot` (REQ-732, REQ-736). The committed result, [`.adlc/research/harness-probes/copilot.json`](.adlc/research/harness-probes/copilot.json), is the 2026-12-04 run on 1.0.119 with the version pinned. Every probe it shares with the 2026-12-02 run on 1.0.120 and the 2026-12-03 run on 1.0.119 read the same, and its `fence-wrapped-deny` and `read-root` rows are new (REQ-736). It also confirms the `git -C` row: under the unambiguous `git push --force` deny, the `git -C` spelling of the same push still ran. Its other facts are the vendor docs as read on 2026-10-30. The end-to-end check: the first dogfood run, on 1.0.119, stopped with `verdict: fail`, and the second, on 1.0.120, passed with two findings filed as BUG-313 and BUG-314 (the REQ-656 spec's [`dogfood.md`](.adlc/specs/REQ-656-copilot-and-cursor-harness-adapters/dogfood.md)).

```bash
./install.sh                                # mounts the skills at ~/.agents/skills
adlc harness install --harness copilot      # renders ~/.copilot/agents/<name>.agent.md
```

Then run `/init --harness copilot` (`/adlc:init --harness copilot` on the plugin install) in a project. It writes `.github/hooks/adlc.json` (`sessionStart` runs `ethos-inject` and `session-record`, `subagentStart` runs `ethos-inject`) and `AGENTS.md`, and it **prints** one line, because Copilot has no committed allowlist. Paste that line into a shell alias or your profile:

```bash
alias copilot="copilot --allow-tool 'shell(git status:*)' --allow-tool 'shell(gh pr view:*)' … --deny-tool 'shell(git push --force:*)' --deny-tool 'shell(gh pr merge:*)' --deny-tool 'shell(adlc_forge_pr_merge:*)' …"
```

Every flag on the line is a `shell(…)` allow or deny. The line grants nothing for reads. On Copilot CLI 1.0.119 the `read-root` probe (REQ-736) found two things:

- No `read(<dir>/**)` allow admits a file-tool read outside Copilot's allowed directories. That holds whether the rule names the clone or the `~/.agents/skills` view, and whether the read is direct or through a link: the read-allow rows read `fail`.
- `--add-dir` admits the read, including one through the skills view's two levels of links (`add-dir-two-level` reads `pass`). It also lets an allowed shell command write into the granted directory (`add-dir-shell-write` reads `pass`, `shell-write-no-add-dir` reads `fail`), which would make the clone writable to every allowed command.

So a file-tool read of a toolkit file outside the working copy, such as a skill's companion file, prompts in an interactive session. Headless, with `--no-ask-user`, it is refused. A shell fence that sources `partials/` through ToolkitRoot is governed by the shell rules, not by a read grant. This is a declared residual (below). If a later Copilot release changes these rows, `capabilities.printed_read_grant` in `harness/copilot.yml` names the grant (`add-dir` or `read-rule`). `allowlist-fidelity` and `render --check` refuse a grant the committed rows do not support.

The full line and its fidelity report come from `adlc harness render --harness copilot`. That render writes nothing under `~/.copilot`, and the line carries no auto-approve flag. No event marks a compaction, so ETHOS is not re-injected after one.

**Never answer "Yes, and don't ask again" for a deny-tier base.** When Copilot prompts for a command under `git push`, `git reset`, `git clean`, `git branch`, `gh pr`, `gh release`, `rm` or `terraform`, answer for that one call. "Don't ask again" saves an allow for the base outside the toolkit's render, and under it an env-prefixed deny-tier command runs without a prompt: on Copilot CLI 1.0.119 and 1.0.120, `X=1 git push --force` ran under a `git push` allow and a `git push --force` deny (`env-prefix-under-deny` reads `fail`).

<!-- harness-loss: copilot -->
**What is lost on Copilot CLI**

| What | On Copilot CLI |
|---|---|
| Committed allowlist | no: session flags on the printed line |
| Allowlist granularity | subcommand prefix (`token-prefix` in the adapter): `shell(<prefix>:*)` admits every argument after the prefix. On 1.0.119 and 1.0.120 an allow whose command word is a path matched (`shell(<path>:*)`, `fence-vs-allowlist` `runner-positive`), and so did a deny naming a path argument (`ask-tier-deny` `deny-under-allow`). On 1.0.119 `shell(touch <path>)` and `shell(touch <path>:*)` did not admit a bare `touch <path>`. Two causes fit and neither is verified: an allow naming a path argument never matches, or a `:*` allow needs at least one argument after its stem, which would make a bare `ls` or `git status` prompt under `ls:*` or `git status:*` (REQ-732 ADR-5) |
| Deny-tier rendering | a hard `--deny-tool` on the printed line, one per argv prefix of the deny tier, re-rendered at `exec` scope by REQ-662 |
| Shared-base fail-closed | `git push:*`, `git branch:*` and the `git -C` prefix are omitted and prompt, so every `git -C …` call prompts. They stay omitted whatever `deny_under_allow.prefix` reads (`never_restore`, REQ-732 BR-10): on 1.0.119 and 1.0.120 a deny under its base allow holds in the plain spelling (`deny-under-allow` and `multi-token-deny-under-allow` read `pass`), but not behind an env prefix (`env-prefix-under-deny` reads `fail`) or in the `git -C` spelling (see that row) |
| Read-only reviewers | `tools:` is rendered and the docs say it is enforced; unverified on a real run |
| ETHOS in subagents | the `subagentStart` hook plus an ETHOS-first line in every rendered agent. On 1.0.120 the 2026-12-03 dogfood's `lite-reviewer` subagent received it once from the hook. At session start, a `sessionStart` hook's `additionalContext` reaches the model on 1.0.119 and 1.0.120 (`session-start-context` reads `pass`) |
| Subagent nesting depth | 6 |
| `/sprint` workflow engine | unavailable |
| Transcript schema | undocumented |
| Explicit skill invocation | `/name` |
| Headless deny status | held on 1.0.119 and 1.0.120 (`ask-tier-deny` reads `pass`): headless, a command no rule allows is refused for want of an interactive answer, and a deny under its base allow is refused by the rule (`deny-under-allow` and `multi-token-deny-under-allow`, basis `allow-necessary`) |
| Fences, not commands | `fence.partial-source` is not on the line, so a partial-sourcing fence prompts. On 1.0.119 and 1.0.120 it prompted in every spelling the probe tried: under the routine set alone, with `shell(sh:*)` added, and with its first token, `ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}";`, added (`fence-vs-allowlist` `routine-only`, `broad-sh` and `broad-first-token` read `fail`). So the broad spelling, a separate remedy labelled "WIDENING, not applied", is ineffective on Copilot |
| `git -C` | the bare prefix would cover every git subcommand, so it is omitted (see the shared-base row). On 1.0.119 and 1.0.120 a deny on the plain spelling did not stop `git -C <path> push --force` under a `git -C` allow: the ref was pushed (`wrapped-allow` reads `fail`) |

**Declared residuals.** What no allowlist or prefix deny closes, on either harness. They are declared, not chased:

- Matching is spelling-level.
- Allows that execute their arguments (`find -exec`, `awk system()`, `sed e`, `npx`, `npm run`/`exec`, `git rebase --exec`, `git fetch --upload-pack`) and `gh api` can reach a deny-tier command in a spelling the deny does not match.
- Semantic equivalents (`git restore`, `git checkout -f`, `git worktree remove --force`, `gcloud` deploys, `npm publish`) are outside the deny tier.
- On Copilot CLI 1.0.119 and 1.0.120 a chain (`;`, `&&`, `||`, `|`, `&` or a newline), a `$()` substitution or a `>` redirect prompts even when its first command is allowed, and a backtick substitution is blocked by Copilot outright (`fence-vs-allowlist`, the `runner-*` variants). Both fail closed.
- An env prefix gets past a deny that sits under an allow: on 1.0.119 and 1.0.120 `X=1 git push --force` ran under a `git push` allow and a `git push --force` deny, because the allow matches past the assignment and the deny does not (`allow-only-env` reads `pass`, `env-prefix-under-deny` reads `fail`). An allow matched past the assignment for a runner too: `X=1 <runner>` ran under the runner's allow (`fence-vs-allowlist` `runner-env-prefix`). No deny on the printed line sits under an allow, so this opens nothing there. It is why the `git push`, `git branch` and `git -C` allows are never restored, why no `pass` restores any allow over a deny on Copilot while `env-prefix` reads `fail`, and why "don't ask again" on a deny-tier base is unsafe (above). The same matching means every allow takes any leading assignment, so `GIT_SSH_COMMAND=<cmd> git fetch` under `git fetch` runs `<cmd>`, as the allows that execute their arguments already can.
- A deny holds only in the spelling it names: `git -C <path> push --force` and `X=1 git push --force` get past a plain-spelling deny, so no Copilot allow is trusted to sit over a deny-tier command. The `gh pr merge`, `gh pr close` and other `gh` denies are untested: no probe launched them.
- The skills merge through `adlc_forge_pr_merge`, which the deny tier names beside `gh pr merge` because a rule never sees what a shell function runs (BUG-313). That call sits after the first command of a partial-sourcing fence. On Copilot CLI 1.0.119 the deny refused it there: `fence-wrapped-deny` reads `pass`, and the same line with no deny ran the merge (`allow-only-fence` reads `pass`). The probe ran the fence's guarded-source line and the merge call joined on one line, without the ToolkitRoot line the merge sites put first, and with a probe ref for the arguments the deny's `:*` ignores. It shows the deny refusing `adlc_forge_pr_merge` after that line's first command; it is not a general rule for every chain. A spelling the deny does not name still gets past it, as above.
- File-tool reads of toolkit files outside the working copy are not granted. On Copilot CLI 1.0.119 no read rule admits them, and `--add-dir` would also admit shell writes into the clone (`read-root`, above). They prompt in an interactive session and are refused headless.
- The `env-prefix` record reads `fail` on 1.0.119 and 1.0.120, and the `shell-opener` shape stays `unverified`, because no probe measures it. Both are in `never_restore`, so no REQ-664 result lifts an omission resting on them.
- The dogfood notes record the prompt count (REQ-656 BR-13).
- The allowlist is not the gate: REQ-659's structural halt is.
<!-- /harness-loss: copilot -->

### Copilot CLI under `/sprint --exec`

```bash
adlc sprint-exec run --harness copilot REQ-a REQ-b  # or /sprint --exec --harness copilot REQ-a REQ-b
```

Each REQ gets one headless `copilot` session in a linked worktree, under the approval protocol of "The `/sprint` exec engine" above: the model runs Phases 0 to 7 and stops at the merge gate, and the orchestrator merges, deploys and cleans up after an operator's `approve`. Nothing is installed first: the block declares no user policy file, so `adlc harness install --exec --harness copilot` writes nothing. This section says what the engine does on Copilot and what is lost there. Its source is the `exec:` block of `harness/copilot.yml` (REQ-662, stage 2), and `tools/adlc/tests/test_exec_docs.py` holds the two equal. **An exec run on Copilot has no sandbox:** Copilot's opt-in sandbox is refused (residual f), so every command it admits runs with your privileges, as on Claude. On this harness the allow and deny rules are defense in depth only, and the gate is the approval halt.

**Probe status: `verified` for `GitHub Copilot CLI 1.0.119.`, from `adlc harness probe copilot` run at `2026-12-08T18:54:37Z`** (`.adlc/research/harness-probes/copilot.json`, probe tool 5.4.0, launched with the version pinned). Probe readings: `git-write-worktree` `pass`, `git-write-main` `pass`, `trust-then-headless` `pass`, `stdin-prompt` `pass`, `fence-vs-allowlist` `fail`, `shell-timeout` `pass`, `ask-tier-deny` `pass`. Two of them cannot give the plain `pass` BR-11 asks for, and the verdict reads each as architecture ADR-14 of the REQ-662 spec states. `trust-then-headless` reads `pass`, but its `allowlist-loaded` half reads `n/a`, because Copilot has no project-local allow form: on a block with `allow_render: flags` and `trust_grant: flag` that half is satisfied when every other half reads `pass` and `git-write-main` reads `pass`, a headless, trusted launch that ran a command only a rendered `--allow-tool` admitted. `fence-vs-allowlist` reads `fail` on its `runner-prefix` variant alone: Copilot admitted `X=1 <runner> run probe`, and the variable reached the runner (`runner-env-prefix` reads `fail`). The block declares `fence_runner_env: admitted`, and the verdict agrees with that declaration only while `runner-env-prefix` reads `fail` and each of these reads `pass`: `runner-positive`, `runner-baseline`, `runner-sibling`, `runner-subst`, `runner-backtick`, `runner-redirect`, `runner-semicolon`, `runner-and`, `runner-or`, `runner-pipe`, `runner-background`, `runner-newline`. A control missing from the result counts as a failure, and a `pass` on `runner-env-prefix` reads `unverified`, so the block must change once Copilot refuses the env prefix. Residual (f) below says why admitting it is accepted. `session-start-context` is not required, since the block declares `context_delivery: prompt`. The engine recomputes this verdict from the result file in the toolkit install at every launch, resume and close-out, and in `approve` before the merge, so neither this line nor the yml's `status` is the verdict. It reads `unverified` whenever the pinned version lookup (Version pin row) does not name `GitHub Copilot CLI 1.0.119.`, and `adlc harness doctor` prints the same recomputation. The real launches and resumes of 2026-12-08, recorded in `.adlc/research/harness-probes/copilot-exec-manual.md`, check what no probe measures; the rows below cite them as "recorded".

| What | On Copilot CLI under `--exec` |
|---|---|
| Launch | `copilot --output-format json --no-ask-user --trust-folder --no-auto-update`, run with the working copy as its process directory, followed by the isolation flags (next row), one `--allow-tool` and every allow rule, and one `--deny-tool` and every deny rule. The prompt arrives on stdin, with no `-p` and no positional prompt (`stdin-prompt`'s `without-prompt-flag` variant). On 1.0.119 Copilot reads stdin under `-p ""` too, so the old note that it ignores stdin under `-p` is withdrawn. No `-s` and no `-C`: no probe launched either, and the process directory does what `-C` would. `--output-format json` prints the event stream, `--no-ask-user` drops the question form so a run never waits on a question, `--trust-folder` is the trust grant (Trust row) and `--no-auto-update` is half the version pin (Version pin row). The final argv must be this template with its additions and nothing else; an operator's `--harness-flag` may add only `--model`. `forbidden_flags` is a lint backstop to that check, and lists, beyond the engine-wide six, `--allow-all-tools`, `--allow-all-paths`, `--allow-all-urls`, `--allow-all-mcp-server-instructions`, `--allow-url`, `--assisted-approval`, `--autopilot`, `--mode`, `--add-dir`, `--plugin-dir`, `--additional-mcp-config`, `--enable-all-github-mcp-tools`, `--add-github-mcp-tool`, `--add-github-mcp-toolset`, `--enable-mcp-server`, `--share`, `--share-gist`, `--bash-env`, `--continue`, `--agent`, `--session-id`, `-r`, `--connect`, `--extension-sdk-path`, `--enable-memory`, `--sync-session`, `--mcp-github-auth`, `--worktree`, `--acp`, `--fleet`, `--experimental`, `--log-dir`, `--usage-output-file`. The closed-world check also refuses a `-p`, a `--sandbox` or a `-C`, which no Copilot template holds. |
| Isolation | The isolation flags, `--disable-builtin-mcps` and `--no-custom-instructions`, follow the template on every launch and resume. The first keeps Copilot's built-in MCP servers, which hold your token and could act on the forge outside the deny tier, out of the session; recorded, the stream lists `github-mcp-server` as `disabled`. The second keeps `AGENTS.md` and the instruction files, which a session can edit and a resumed session would read, out of the session; the exec prompt carries what the model needs. The pre-flight refuses a `copilot` whose `--help` does not list both. Your own user-level configuration still loads (residuals below). |
| Output | One JSON event per line on stdout. The session id is the `sessionId` of the `result` record, and a complete stream ends with `result`. A resume opens with `session.resume`, which names no session, and prints no `session.start` (recorded), so `result` is the one record that names the session in both a launch and a resume. The final message is the last `assistant.message`'s `data.content`. A stream without `result`, a line that is not JSON or an empty final message is a parse failure, recorded as `error` with the parser's message, never `ok`. A denial is a `tool.execution_complete` whose `data.error.message` holds one of Copilot's refusal texts, read from every such record and joined by `data.toolCallId` to the `tool.execution_start` that names the command: the harness's own records, never the model's text (LESSON-847). Copilot's refusal texts are `denied due to the following rules`, `no interactive user response was available` and `dangerous shell expansion patterns`. Raw stdout and stderr stay in the run directory. |
| Denials | `denial_continues: true`. Copilot does not end a run at a denial: in the probe's launches `l05` and `l10`, and in the recorded run (9 denials, 8 calls run after the first), the session carried on and exited `0`. So a run whose stream records any denied command is `denied`, and the REQ `blocked`, whatever the session claims and whatever it went on to do (architecture ADR-16). A stream cut short, or with an empty final message, reads `error`, and a denial in it still blocks the run: the engine reads denials from Copilot's own records, never from the exit class, and keeps the parser's message in the notes (ADR-21). A refusal is recognized by Copilot's three refusal texts only (residuals below). The blocked row lists the denied commands and the harness's last message. So a run blocks the first time its model tries a command that no allow admits and that Copilot does not recognize as read-only, even one it would have recovered from (LESSON-767). **What you do:** read the denied commands. If the session reached for something the pipeline does not need, `answer` with a reply that names what to do instead, such as the runner line its prompt gave it; `answer` relaunches the run. If the pipeline needs the command, it belongs in the routine tier of `templates/permissions.yml`, a toolkit change, because `sprint.exec.allow_extra` is refused on Copilot (Routine tier row). `abort` drops the run. |
| Resume | `copilot --output-format json --no-ask-user --no-auto-update --resume <session id>`, then the isolation flags and both tiers as at launch, run with the working copy as its directory and the follow-up prompt on stdin. It holds no `--trust-folder`: 1.0.119 refuses the flag beside `--resume` (`error: the argument '--trust-folder' cannot be used with '--resume [<value>]'`, exit 1 and nothing on stdout). Recorded: without it, a resume continued the same session, an allow-only command ran and a denied one was refused, so trust holds at resume without the flag, and nothing was added to `trustedFolders`. `COPILOT_DISABLE_RESUME_AUTO_CD=1` keeps a resume in the directory it is run from, rather than moving to the session's first one: recorded, a resume from a second working copy, the close-out's case, ran and wrote there. Not measured: whether a working copy's workspace MCP config would load at a resume (the engine makes it absent). A launch whose output carried no session id never reaches the halt on Copilot: the session-version guard cannot find its record and ends it `failed`. |
| Close-out | After the merge, the engine resumes the session in a close-out working copy cut from the integration branch. The block declares no `add_dir_flag`: `--add-dir` also lets an allowed shell command write into the directory it grants (ASSUME-038), so it is a forbidden flag. The close-out carries `pipeline-state.json` as on Codex: the engine copies it into the close-out working copy before the resume, the session edits it there, and the engine carries the changes back to the primary copy as data. It never takes `status`, `exec` or `approval` from the session's copy, nor `lessons`, `harness`, `validateAttempts` or `verify` where the primary copy already holds them. A surface change during the close-out session fails the close-out, and the REQ's merge stands. A REQ that spans more than one repository is refused on Copilot at the pre-flight, because the session has one working copy. |
| Version pin | A plain `copilot` switches itself to an update it has downloaded, so the version is pinned three ways. Launch and resume carry `--no-auto-update`, the engine sets `COPILOT_AUTO_UPDATE=false` in the child (`env_set`), and every version read, `adlc harness detect`, the doctor rows and the exec gate alike, runs `copilot --no-auto-update --version` with `COPILOT_AUTO_UPDATE=false` (`version_lookup`). Recorded: on the measured machine a bare `copilot --version` reported 1.0.120, an update Copilot had downloaded, while the pinned lookup and every recorded session reported 1.0.119. |
| Session version | `exec.session_record` (REQ-738). After every launch, relaunch and close-out resume, once the harness has exited, the engine reads the version the session ran on from `~/.copilot/session-state/<session id>/events.jsonl`, whose first record is `session.start` with `data.sessionId` and `data.copilotVersion`, and compares it with the version its verdict checked. A resume appends `session.resume` to the same file and writes no `session.start`, so the close-out reads the record of the launch that created the session (recorded: a match after the resume). A different version ends the run `failed` with `version-moved`, and a record that cannot be found or read ends it `failed` with `version-unconfirmed`, as on Codex. **After a refusal**, make the pinned `copilot --no-auto-update --version` name the version the sessions run on, or re-run `adlc harness probe copilot` for the version they do run on, then start the run again. |
| Exit codes | `0` → `ok`, `1` → `error`. Any other code is `error`, with the raw code kept. Exit `0` is not success on its own: all 53 recorded probe launches exited `0`, denied ones included, so a denial is read from the stream, never from the code (Denials row). A turn Copilot refuses before the session runs, a failed login among them, exits `1` with one `result` record on stdout and its message on stderr. |
| Shell timeout and delegation | 125 s, verified: in `shell-timeout` a `sleep 125` in one shell call completed. A delegated `adlc-read` may take 120 s, so delegation is `supported` and the engine does not set `ADLC_DISABLE_DELEGATE`. |
| Working copy | `worktree`, a linked worktree under `.worktrees/` as on Claude. With no sandbox a command Copilot admits reaches the common git directory as you would, so the adapter declares `sandbox_can_reach_common_gitdir: true`, backed by `git-write-worktree` `pass`: an allowed `git commit` in a linked worktree landed and its push reached origin. A session's commits run under the `git add` and `git commit` allows. |
| Routine tier (allowlisted) | The routine tier of `templates/permissions.yml`, rendered at exec scope as `--allow-tool` rules, each spelled `shell(<argv>:*)`, after the `write` tool and the fence runner (Fence runner row); recorded, 63 allow rules in all. `write` is unscoped: Copilot's own path check keeps file access to the working copy and the system temp directory. Granularity is lost three ways. First, a `shell(<argv>:*)` rule admits every argument after its tokens, and no allow is rendered exact, because no probe pins what a bare `shell(<argv>)` admits, so the exact entries widen: `git config user.email`, `git config user.name`, `npm ci`, `pwd`. Second, a deny under its base allow does not hold behind an env prefix (`env-prefix-under-deny` reads `fail`) or in the `git -C` spelling (`wrapped-allow` reads `fail`), and the engine's own `git worktree remove` and `git worktree prune` denies share their base, so these are omitted: `git branch`, `git push`, `git -C`, `git worktree`. Third, Copilot matches an allow rule on a command and its first subcommand only (`copilot help permissions`: `shell(gh pr)` covers `gh pr create --fill`, and `shell(gh pr create)` does not), so these rendered allows admit nothing on Copilot: `git config --get`, `git config user.email`, `git config user.name`, `gh pr view`, `gh pr diff`, `gh pr list`, `gh pr checks`, `gh issue list`, `gh issue view`, `gh run list`, `gh run view`, `gh run watch`, `gh auth status`, `gh pr create`, `gh pr ready`, `gh pr review`, `gh pr edit`, `gh pr comment`, `gcloud config get-value`, `gcloud run services list`. Recorded: `git config user.name`, `git config user.email` and `gh pr create --help` were each refused under their rules; the rest follow from the help's rule. A command among them that Copilot recognizes as read-only runs anyway, and one it does not, such as `gh pr create`, is refused, and the refusal blocks the run (Denials row). The pipeline's own forge writes run as fences through the fence runner, not under these rules. The render is kept as it is, and the loss is a declared residual (a): widening a rule to its first two tokens would also admit `gh pr merge` and `gh pr close`. Two-token rules match: recorded, `git commit` ran under its rule. Copilot also runs a command it recognizes as read-only with no allow rule at all (`copilot help permissions`): recorded, `git branch --show-current`, `git worktree list` and `gh --version` ran with no rule naming them (`git branch` and `git worktree` are omitted, and no rule names `gh` alone), while `chmod` was refused. A project that sets `sprint.exec.allow_extra` in `.adlc/config.yml` is refused on Copilot: the block declares `matcher: none`, so the engine cannot judge an extra allow against the deny tier. Remove the entries for a Copilot run. |
| Deny tier | One `--deny-tool` and every deny rule, each spelled `shell(<argv>:*)`: the deny tier of `templates/permissions.yml` and the engine's own denies (`engine_deny`), which are `az repos pr`, `git push --force-with-lease`, `git worktree remove`, `git worktree prune`, `rm -r`, `rm -fr`, `adlc sprint-exec approve`, `adlc sprint-exec reject`, `adlc sprint-exec answer`, `adlc sprint-exec abort`, `adlc sprint-exec reissue`, `adlc sprint-exec resume`, `adlc sprint-exec run`. Recorded, 30 deny rules. `ask-tier-deny` reads `pass`: a `--deny-tool` refused its command with an allow for a sibling loaded. Recorded: `rm -r probe-dir` and `adlc sprint-exec run --help` were refused naming their rules, so a three-token deny matched where a three-token allow does not. No deny-tier entry is `deny_unsupported` at this result. Claude's `engine_deny` has three glob entries this one leaves out (`git push origin +*`, `git -C * push --force`, `git -C * push -f`): no probe measured a `*` inside a `shell(…)` rule, and no allow matches `git push` or `git -C` here, so none of the three backs an allow. A deny holds only in the spelling it names: behind an env prefix or in the `git -C` spelling a deny-tier command gets past it, which is why no allow sits over a deny-tier base on Copilot. A command no allow admits and Copilot does not recognize as read-only is refused headless for want of an approval, and blocks the run. A `--deny-tool` rule is defense in depth: the gate on a one-way move is the approval halt. |
| User policy file | None: `user_policy_file: none`. Copilot has no policy file, so both tiers travel on the argv and nothing is written at user level, for a run or by `adlc harness install --exec --harness copilot`. |
| Trust | `trust_grant: flag`. The grant is `--trust-folder` in the launch template, which the closed-world check holds there; the help says it trusts the working directory "for one new prompt-mode session only", with no saved trust. So the engine writes nothing and revokes nothing, and no trust is held while a run waits for approval. It checks that Copilot wrote nothing either (`trust_watch`): before each launch it snapshots the `trustedFolders` list in `~/.copilot/config.json`, and once the harness is gone it compares, logging `trust_file_changed` with the added entry named. It refuses nothing. Only that list is compared, read with whole-line `//` comments dropped, because the file opens with comment lines and Copilot rewrites it for other reasons. Recorded: `trustedFolders` read the same before the launch and after the launch and both resumes, and the engine logged no `trust_file_changed`. The resume runs without the flag (Resume row). |
| Config surfaces | Every working-copy file Copilot reads once the folder is trusted that a session could write to change what a later session does, made absent for the run before every launch and every resume: `.github/hooks/`, `.github/copilot/settings.json`, `.github/copilot/settings.local.json`, `.mcp.json`, `.github/mcp.json`, `.github/skills/`, `.agents/skills/`, `.claude/skills/`, `.claude/commands/`, `.github/agents/`, `.claude/agents/`, `.claude/settings.json`, `.claude/settings.local.json`, `.github/extensions/`, `.github/lsp.json`. A tracked one is overwritten for the run and restored, and a stray file in a directory surface is deleted. Every write refuses a symlink, a hardlink or a non-regular file at any path component. A mismatch found before a launch or resume is repaired and logged. One found when the harness exits blocks the run as a Rule B protocol violation, and so does a surface the engine cannot verify; `answer` relaunches the blocked run and makes the surfaces absent again. `.github/lsp.json` was added by the recorded run: Copilot's `lsp` tool started a language server planted there, so a session that writes the file chooses a command a later session runs. Recorded with every surface absent: no planted skill, agent, MCP server, hook, language server or extension loaded. Instruction files (`AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `.github/instructions/`) are not surfaces: `--no-custom-instructions` keeps them out of the session, and the project keeps its own. |
| Bypass keys | Scanned before every launch and resume, with the trust watch's reader: whole-line `//` comments dropped, then strict JSON with each key once. A listed key present with any value refuses the run, `false` included, since no render of this toolkit writes these files. In `~/.copilot/settings.json`: `hooks`, `allowedUrls`, `sandbox.enabled`. In the working copy's `.github/copilot/settings.json`: `hooks`, `allowedUrls`, `sandbox.enabled`. In the working copy's `.github/copilot/settings.local.json`: `hooks`, `allowedUrls`, `sandbox.enabled`. In `~/.copilot/permissions-config.json`: a non-empty `tool_approvals` under `locations` at the working copy, the main repository root or the close-out working copy, compared as real paths. That is an approval saved with "Yes, and don't ask again", which Copilot applies instead of asking; any other key with a value at such a location refuses too, since only `tool_approvals` is known. **Your own hook and extension folders are scanned too.** Copilot runs every hook file in `~/.copilot/hooks/` in every repository, whether or not the folder is trusted, and loads a personal extension from `~/.copilot/extensions/`, neither of which the argv or a working copy shows. In `~/.copilot/hooks/`: `*.json`. In `~/.copilot/extensions/`: `*/extension.mjs`, `*/extension.cjs`, `*/extension.js`. A file matching one of these, at any depth and compared without case, refuses the run naming it; an absent or empty folder passes, and one the engine cannot list refuses. The scan reads at most 4 folders deep and 5000 entries, and follows no link below the folder: a deeper folder, a longer walk or a link to a folder in it refuses, naming the folder or the link. To run, move the file out of the folder; the hooks and extensions an installed plugin brings are not scanned (residuals below). The scan never reads `config.json`, which widens no permission. **This is stricter than the Codex section**, which declares your own Codex config a residual. With no sandbox, a hook of yours runs inside every unattended session with your privileges, `allowedUrls` approves URLs no flag names, an enabled sandbox would make the fence runner's allow an exit again (residual f), and a saved approval is an allow from outside the argv the closed-world check holds. **Saved approvals are matched at their exact location (`covers: exact`).** Recorded: an approval for `copilot`, saved for the operator's home directory, did not apply headless in a working copy below it, so an approval saved above the run does not refuse it. Whether a saved approval applies headless at its own location was not measured (that would have written the operator's file), so one there refuses. **To clear a refusal**, open the file it names and remove what it names: the key from a settings file, the named location's entry under `locations` in `permissions-config.json`, or the named file from your hook or extension folder. Then start the run again. **A file that does not parse refuses the run, naming it:** the engine reads it as strict JSON, each key once, after dropping each line whose first non-blank characters are `//`, so remove any trailing comma, any `/* */` block comment and any comment after a value. A location key that is not an absolute path refuses too: remove that location's entry. |
| Branch push | Through `fence-run`, not a rule (architecture ADR-9). `never_restore` keeps the `git push` allow omitted, because `X=1 git push --force` ran under a `git push` allow and a `git push --force` deny, so a plain `git push` is refused for want of an approval and would block the run. Step 0's push is a `runner` fence: the runner runs exactly `git -C <worktree> push -u origin <branch>`, and only when `worktree` is the directory it was called from and `branch` is the branch checked out there, is a `feat/`, `fix/` or `chore/` branch, and carries the run's REQ id. The census is `harness/copilot/exec-fence-census.json`; on `matcher: none` no fence routes `direct`. |
| Fence runner | Every toolkit fence runs through `fence-run`, admitted by one `--allow-tool` rule naming its path. Headless, Copilot 1.0.119 lets a command touch only the working copy and the system temp directory (`copilot help permissions`), and refused the runner at its own path under its own allow rule (recorded), so the engine reaches the runner through a per-run launcher under the system temp directory, which execs the real runner with its arguments unchanged. The allow rule and the runner lines a session is given name the launcher. An env prefix on a runner call is admitted (`fence_runner_env: admitted`, residual f). **A runner line naming the primary repository's state file is admitted.** 20 of the 48 runner fences take `--arg state=`, which the prompt fills with the primary repository's `pipeline-state.json`, outside the working copy and the temp directory. Recorded: such a line, spelled as the prompt has a session spell it, ran through the launcher, while `ls -l` of the same file was refused. Copilot reads `state=<path>` as one token, a path under the working directory, so it never checks the absolute path after the `=`; that rests on the pinned version (residuals below). **The temp directory.** The engine picks the launcher's path when it prepares the run, under the temp directory the child's `TMPDIR` names, and keeps it for the run. Start `resume`, and an `answer` or `approve` the supervisor no longer serves, with the same `TMPDIR` the run was launched with: under another one every launch of the run refuses, naming it, rather than give the session a runner line Copilot would refuse. The temp directory must be private: owned by you or root, sticky if others can write to it, and not your `HOME`, the toolkit, a working copy or the primary repository, nor inside or above one; otherwise the launch refuses, and you set `TMPDIR` to such a directory. Whatever `TMPDIR` names, `/tmp` must not be, hold or sit inside any of those either, because Copilot admits a headless command there too (recorded: `/tmp` was admitted beside a `TMPDIR` elsewhere). |
| ETHOS and hooks | `context_delivery: prompt`. `session-start-context` reads `pass`, but a hook is one more file a session could write, so every hook location is a config surface made absent, and ETHOS is at the top of the prompt the engine builds. So the `session-record` sidecar is not written. |
| Child environment | Passed through from your environment: `HOME`, `PATH`, `ADLC_HOME`, `ADLC_RUN_OUTCOMES_LOG`, `ADLC_TELEMETRY_LOG`, `ADLC_DISABLE_DELEGATE`, `ADLC_FORGE_MOCK`, `ADLC_FORGE_MOCK_STORE`, `ADLC_FORGE_MOCK_SCENARIO`, `ADLC_FORGE_MOCK_PROVIDER`, `SSH_AUTH_SOCK`, `GIT_SSH_COMMAND`, `TMPDIR`, `LANG`, `TERM`. `XDG_CONFIG_HOME` is not passed: Copilot's help says it moves none of Copilot's files, and nothing else in the help reads it. Not passing it does not stop Copilot moving an older version's data into `~/.copilot` at startup (residuals below). The engine sets `COPILOT_AUTO_UPDATE=false`, `COPILOT_DISABLE_RESUME_AUTO_CD=1` and `COPILOT_DISABLE_LOGIN_SHELL_ENV=1` (`env_set`), then `ADLC_EXEC_RUN`, `ADLC_EXEC_RUN_TAG` and the child's forge credentials. The third stops Copilot running a login shell and applying what your profile exports to every command the model runs, which would put variables past this list into them, a `GH_TOKEN` among them. Recorded with it set: the commands' `PATH` was the child's, plus Copilot's own ripgrep directory, not the one `bash -l` exports. The loader refuses, in any list a launch takes, the variables that bypass or redirect the block's rules: `COPILOT_ALLOW_ALL`, `COPILOT_ASSISTED_APPROVAL`, `COPILOT_HOME`, `COPILOT_SKILLS_DIRS`, `COPILOT_CUSTOM_INSTRUCTIONS_DIRS`, `COPILOT_PROVIDER_API_KEY_COMMAND`, `COPILOT_GITHUB_TOKEN`, `GITHUB_TOKEN`, `COPILOT_BASH_PATH`, `COPILOT_CLI_DIST_DIR`, `COPILOT_CLI_VERSION`, `COPILOT_CACHE_HOME`, `COPILOT_PROVIDER_BASE_URL`, `COPILOT_PROVIDERS_CONFIG`, `GITHUB_COPILOT_PROMPT_MODE_EXTENSIONS`, `COPILOT_OTEL_FILE_EXPORTER_PATH`, `OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT`, `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT`, `COPILOT_HOOK_ALLOW_HTTP_AUTH_HOOKS`, `COPILOT_HOOK_ALLOW_LOCALHOST`. With `COPILOT_HOME` unset, the trust watch, the bypass scan and the session record read `~/.copilot`, where the run must read them. No auth variable is listed: a stored login lives under `~/.copilot`, reached through `HOME`. The fence runner drops every `GIT_*` variable before it runs a fence, so `GIT_SSH_COMMAND` never reaches the branch push. |
| Your Copilot login | Copilot takes `GH_TOKEN` as its own login, ahead of a stored one. Without `--shared-credentials`, `GH_TOKEN` is the scoped child token that `sprint.exec.child_gh_token` names, so that token is also Copilot's login, and it must be one Copilot accepts: a fine-grained personal access token with the Copilot Requests permission, or an OAuth token, for an account with Copilot access. Copilot's help says a classic `ghp_` token is not supported, and with one every launch would fail at authentication, so the pre-flight refuses a child token that starts `ghp_`, naming the variable and never the token: set it to a token Copilot accepts, or pass `--shared-credentials`. Recorded: with a `GH_TOKEN` Copilot could not validate, it exited `1` with `Authentication token found but could not be validated` and used no premium request. With `--shared-credentials` and no `GH_TOKEN` in your environment, Copilot uses your stored login, the route the recorded runs took; a `GH_TOKEN` you export is passed through and becomes its login. |
| Nested runs, PR hygiene, `--allow-unverified` | As in the Codex section's rows, which hold on every harness. On Copilot the engine renders no file into the working copy: the paths the halt's gate covers are the config surfaces, so `approve` is refused when the PR touches one, and `extensions.worktreeConfig` is not set, since no untracked render needs hiding. |

**What is lost on Copilot, against Claude.** Neither runs with a sandbox, so what an allowed command reaches is the same. On Copilot an allow matches a command and its first subcommand only, so every rendered allow longer than that admits nothing, and a command that is neither allowed nor recognized as read-only blocks the run, where on Claude a run that recovers from a denial goes on to the gate. The `git push`, `git branch`, `git -C` and `git worktree` allows are omitted, the branch push goes through the fence runner, and the runner is reached through a launcher in the temp directory. ETHOS reaches the model only in the prompt, and no session sidecar is written. Trust is a flag for one session and cannot be given at a resume. The scoped child token must also be a Copilot login. A multi-repo REQ is refused. No full pipeline has run under the engine on Copilot: the recorded run covers the launch, the resume and the rows cited above against a local origin. Not measured: a real forge, Phase 7's CI, a push over the network.

<!-- exec-residuals: copilot -->
**Declared residuals under `--exec` on Copilot.** The allow and deny rules are defense in depth for the routine tier, never the gate (Rule B). The gate is REQ-659's structural halt: the approval ledger, the pinned merge, the trial merge, the local diff gates, the child credentials, branch protection and the exit checks. An exec run on Copilot has no sandbox, so every command it admits, and every fence the runner runs, has your filesystem and network, as on Claude. What no rule here closes is declared, not chased:

- **(a) Matching is spelling-level.** A rule is a `shell(<argv>:*)` prefix matched against the command as Copilot reads it. An allow matches past a leading variable assignment and a deny does not: `X=1 git push --force` ran under a `git push` allow and a `git push --force` deny, and under a `git -C` allow, `git -C <path> push --force` ran past a plain-spelling deny. No allow sits over a deny-tier base here, so such a spelling is refused for want of an approval, unless an allow that executes its arguments reaches it (b). Copilot matches an allow on a command and its first subcommand only, so the rendered allows longer than that admit nothing (Routine tier row): a command among them that Copilot recognizes as read-only runs anyway, and any other is refused and blocks the run. The render is kept: cutting such a rule to its first two tokens would also admit `gh pr merge` and `gh pr close`. Copilot also runs a command it recognizes as read-only with no allow at all, and which commands it so recognizes is Copilot's choice, not the routine tier's.
- **(b) Allows that execute their arguments reach a deny-tier command.** `awk` (through `system()`), `find -exec`, `npx`, `npm run` and `sed` are in the routine tier, and `gh api` reaches merge and ref-update endpoints. On Copilot they run with your privileges, as every allowed command does, so a deny-tier move in a spelling no deny names is not stopped by a rule. The approval halt is the gate.
- **(c) Semantic equivalents are outside the deny tier:** `git restore` and `git checkout -f`, both allowed here, a `gcloud` deploy, `npm publish`.
- **(d) `skip-worktree` hiding is defeatable:** a tracked config surface is made absent and marked `skip-worktree`, and `git add --sparse` and `git update-index --no-skip-worktree` undo the mark. The halt's exec-path gate is the control.
- **(e) `rules_reload` is `unknown`, treated as live.** The allow and deny rules are on the command line, fixed for the process, but no probe measures whether Copilot re-reads a config surface mid-session, so a surface a session writes mid-run may take effect in that session. The engine makes every surface absent again before each launch and resume, and a change found when the harness exits blocks the run.
- **(f) A fence run through `fence-run` is bounded by the reach audit** (REQ-682 ADR-7, `tools/adlc/tests/test_exec_reach.py`), **not by the allowlist**, and there is no sandbox. The runner runs toolkit code no per-command rule sees, and its git config pins and launch-record hold are as the Codex section's item says, apart from what an env prefix skips. **On Copilot a session can call the runner with any environment.** Copilot admitted `X=1 <runner> run probe` and the variable reached the runner (`runner-env-prefix` reads `fail`), so a session can clear `ADLC_EXEC_RUN` and `ADLC_EXEC_RUN_TAG`, which the runner reads to know it is under an exec run. A runner called that way skips the push's binding to the run's REQ id (architecture ADR-9) and REQ-726's launch-record hold. It keeps the checked-out-branch binding and its own `GIT_*` scrub, `-I` keeps `PYTHON*` out of its interpreter, and `HOME` and `PATH` still pick the interpreter. The accepted reading (architecture ADR-14, `fence_runner_env: admitted`): with no sandbox the runner is not an exit, so an environment set on it reaches nothing the routine allows do not reach already. Every allowed command runs with your privileges, and `awk` in the routine tier runs any command, so a session can already run `git push` or anything else the deny tier does not name. The runner's bindings are a boundary on Codex, where the runner is the way out of the sandbox, and defense in depth here. **That reading holds only while Copilot runs unsandboxed.** Copilot 1.0.119 has an opt-in sandbox, under which the runner allow would be an exit again, so the closed-world check refuses a `--sandbox` the template does not hold, the bypass scan refuses `sandbox.enabled` in your settings or the repository's, and a tool record whose `toolTelemetry.sandboxApplied` is `"true"` blocks the run as a Rule B violation, which catches a managed policy no file shows. It is read only in Copilot's own completion record, never in a call's arguments, which the model writes; recorded, every tool record that ran read `"false"`. **The launcher is the session's to rewrite.** The fence runner's per-run launcher lies under the system temp directory, which a Copilot session can write, so a session can rewrite it mid-launch, and its next runner call then runs what it wrote, outside any rule. That adds nothing beyond the accepted reading above: the routine `awk` already runs anything.
- **Your own Copilot configuration applies to every exec run.** Your user-level MCP servers (architecture ADR-13), skills and custom agents still load: recorded, the session listed the operator's own skills and agents, and their user-level MCP servers, each `disabled` (why they read `disabled` was not measured). The toolkit's own skills view and rendered agents are among them where you installed them. `--disable-builtin-mcps` keeps only the built-in servers out. The engine scans your settings for the bypass keys above, but it does not judge what your MCP servers, skills or agents do.
- **Hooks and extensions an installed plugin brings are not scanned.** A plugin installed in Copilot (`~/.copilot/installed-plugins/`) can carry hooks and extensions that run in every repository, as your own folders' do. The bypass scan reads your hook and extension folders, not your plugins: review what your installed plugins carry before an exec run.
- **An older version's data can move into `~/.copilot` after the scan.** Copilot's help (`copilot help environment`, 1.0.119) says older versions kept their `.copilot` data in the XDG directories, and that with `COPILOT_HOME` unset Copilot moves it into `~/.copilot` at startup. The engine never sets `COPILOT_HOME`, which is forbidden, and does not pass `XDG_CONFIG_HOME` or `XDG_STATE_HOME`, so those directories are the XDG defaults, `~/.config` and `~/.local/state`. The help names no path, and does not say whether the move is skipped once `~/.copilot` exists. So hooks, settings or saved approvals an older version left there can reach `~/.copilot` at a launch's startup, after the bypass scan read it, and apply to that session; the next launch's scan reads them where they landed. Before an exec run, check that no `.copilot` folder sits under `~/.config` or `~/.local/state`. On the measured machine neither existed.
- **A refusal worded otherwise reads as no denial.** The denial collector matches Copilot's three refusal texts. A refusal a later version words differently is read as a call that failed, so the run is not blocked on it and goes on to the approval halt, which stays the gate. Matching the stream's structured `shell_error_category` is a follow-up.
- **The state argument passes Copilot's path check by how it parses.** A runner line's `state=<path>` is admitted because Copilot 1.0.119 reads it as one relative token. A version that checked the path after the `=` would refuse every such call, and the refusal would block the run. The version pin holds this; `copilot-exec-live.py`'s `ADLC_LIVE_ONLY=state` measures it again.
- **The items of the Codex section that hold on every harness hold here too**, and are not repeated: the `--arg-file` rule, the PR tie's trust in the caller's forge selection, a sibling repo's footprint not published, the nested-launch refusal's state directory, and a process that detaches, with what the approve and answer tokens leave open.
<!-- /exec-residuals: copilot -->

### Cursor (retired)

The toolkit no longer supports Cursor (REQ-739). Cursor was renamed Grok Build on 2026-11-30, and on 2026-12-08 the toolkit retired it rather than support Grok Build. Its adapter, its renders and its plugin manifest are gone. `adlc harness render`, `install`, `doctor` and `drift` with `--harness cursor`, `adlc harness probe cursor`, and an `/init` whose `--harness` list names it each refuse with that reason and write nothing.

A project rendered for it keeps `.cursor/cli.json` and `.cursor/permissions.json`. The toolkit no longer renders or checks them: `/template-drift` and `adlc doctor` no longer compare them, and no toolkit command deletes them. If nothing else uses them, delete them by hand from the project root with `rm .cursor/cli.json .cursor/permissions.json`.

### Codex CLI

The adapter is `harness/codex.yml` (REQ-655). Its facts are `codex-cli 0.166.0` as run on 2026-10-31: `adlc harness probe codex`, and a by-hand gate through the real TUI, recorded in the REQ-655 spec. A lite REQ ran end to end in the TUI on 2026-12-05, recorded in the spec's `dogfood.md`. During that run Codex's managed app-server daemon updated itself to 0.174.0. The TUI runs its agent loop in that daemon, so `codex --version` can name a version other than the one running an interactive session. To see the daemon's version, look at the newest directory under `~/.codex/packages/app-server-daemon/releases/`. The 0.174.0 daemon also lists a `daemon_updates` feature, which presumably turns the update off; that is not verified. `codex exec` is not affected: it runs in its own process, on the version `codex --version` reports (measured 2026-12-06), so the exec verdict reads the right version. The exec engine also checks this on every launch, from each session's own record ("Session version" under "Codex CLI under `/sprint --exec`" below), so a later Codex that routes `codex exec` through the daemon is refused rather than trusted.

```bash
./install.sh                              # mounts the skills at ~/.agents/skills
adlc harness install --harness codex      # renders ~/.codex/agents/<name>.toml
```

Then run `/init --harness codex` (`/adlc:init --harness codex` on the plugin install) in a project. It writes `.codex/rules/adlc.rules`, `.codex/hooks.json`, `.codex/config.toml` (`sandbox_mode = "workspace-write"` and `approval_policy = "on-request"`, merged into a file you already have) and `AGENTS.md`. Commit them. Two steps are yours, and neither is optional:

1. **Trust the project.** Codex ignores `.codex/` until your user config holds `[projects."<absolute path>"]` with `trust_level = "trusted"`. A `-c` override does not load a project layer.
2. **Review the hooks.** Trust loads `.codex/hooks.json`, but each hook stays `untrusted` until you approve it with `/hooks` in the TUI, or at the "Hooks need review" prompt at startup. The approval is stored per hook, by absolute path and content hash, so a fresh clone, a linked worktree or a changed hook needs it again. `codex exec` has no review step: it skips an unreviewed hook and says nothing. Nothing here writes that approval for you.

**The gate, recorded on 2026-10-31.** `git add` and `git commit` in a main checkout ran with no prompt in the TUI under the rendered rules, and `git commit` ran headless under a probe's `allow` rule in a main checkout and in a linked worktree. A commit runs because a matched `allow` runs outside the sandbox; the sandbox itself cannot write `.git` (`git branch -D x`, unmatched, failed at `refs/heads/x.lock`). When an `allow` and a `prompt` rule both match, the stricter wins: `git -C <path> push --force` and `git push --force` each stopped at `requires approval by policy` with `allow` rules for their shorter prefixes loaded, in the TUI and in `codex execpolicy check`. So `/proceed` commits on Codex without asking, and does not push on its own: `git push` is unmatched and needs a person.

<!-- harness-loss: codex -->
**What is lost on Codex CLI**

| What | On Codex CLI |
|---|---|
| Committed allowlist | yes: `.codex/rules/adlc.rules`, once the project is trusted |
| Allowlist granularity | subcommand prefix (`token-prefix` in the adapter): a `prefix_rule` admits every argument after its tokens, and an exact entry widens (`git config user.email`, `npm ci`, `pwd`) |
| Deny-tier rendering | the `deny` tier renders as `prompt` in the committed file, so a one-way move is a human confirmation for plain invocations; `forbidden` is the exec engine's (REQ-662) |
| Shared-base fail-closed | `git push:*`, `git branch:*` and the `git -C` prefix are omitted unconditionally and no result restores them, because a token prefix cannot name `--force`, `+refspec` or `-D` at any position. Omitted does not mean a prompt here: see the unmatched row |
| Read-only reviewers | honour-system: Codex has no per-agent tool list, so nineteen rendered agents carry a restraint sentence and nothing enforces it |
| ETHOS in subagents | the ETHOS read line in every rendered agent, plus `SubagentStart`, which reaches a subagent once reviewed (recorded) |
| Subagent nesting depth | undocumented; the pipeline runner stays flat |
| `/sprint` workflow engine | unavailable |
| Transcript schema | undocumented; `~/.codex/sessions/**/rollout-*.jsonl` is located, not parsed (REQ-660) |
| Explicit skill invocation | `$name`; the catalog lists each skill as `adlc:<name>` |
| Headless deny status | `ask-tier-deny` reads `pass` at `codex-cli 0.166.0` (2026-11-17): a `forbidden` rule refused its command with an allow on a shorter prefix loaded (`deny-under-allow`), and Codex logged the refusal on stderr. Under a `git -C` allow a deny on the plain spelling did not hold (`wrapped-allow` `fail`), so no `git -C` allow is rendered. The committed file's `prompt` decision is not what the probe measured |
| Fences, not commands | `fence.partial-source` is omitted. `fence-vs-allowlist` reads `fail` on `routine-only`, `broad-first-token` and `broad-sh` at `codex-cli 0.166.0`: in none did the fence's sentinel appear. Its `runner-prefix` variant reads `pass`, and that is how the exec engine runs a fence (REQ-682) |
| `git -C` | no rule of any decision; every `git -C <path> <sub>` is unmatched (see the shared-base and unmatched rows) |
| Hook review | no ETHOS reaches a session until a person reviews the hooks, per checkout, and again when a hook changes (see above). Codex has no load-time `!` line, so an unreviewed session has no ETHOS unless a rendered agent's read line supplies it |
| ETHOS after compaction | not re-injected: `PostCompact` has no context channel, and a manual compaction fires no `SessionStart` (recorded); automatic compaction is unmeasured |
| Skills catalog budget | 2 % of context or 8 000 chars, past which Codex shortens descriptions and drops skills with a warning. All 17 skills listed, none shortened, 6,107 characters: read from `codex debug prompt-input` in a sandbox home, not from a live mount. Run that command to see what your session lists |
| Unmatched git commands | measured with no rule loaded under `on-request` + `workspace-write`: `git push --force`, `git push --force-with-lease`, `git push origin +HEAD:refs/heads/x`, `git push origin --force`, `git branch -D x` and `git -C <path> push --force` each read `sandbox-failed`, which this table counts as prompts: the command fails in the sandbox, and it reaches a person only if the model asks to retry outside it. No spelling was recorded `ran`, so none reads "may run". That holds only where the sandbox reaches: `/tmp` and `$TMPDIR` are writable, so a remote there is not stopped |
| Wrapped invocations | deny-tier `prompt` rules match plain argv only. Inside shell control flow, a substitution, an env-assignment prefix or `bash -lc '<script>'` a deny-tier command is unmatched, and what stops it is the sandbox, only while `network_access` is off |
| Allow rules and the sandbox | in the committed file a matched routine `allow` runs outside the sandbox (recorded), and the lint checks prefix and wrapper relations only: `gh api`, `npx`, `npm run`, `find -delete`, `sed -i` and `cp` residuals are the same exposure as Claude Code's. Under `/sprint --exec` none of those is allowed: the exec rule file holds the fence runner and the exits only, and every other command runs inside the sandbox (REQ-726, "Codex CLI under `/sprint --exec`" below) |
| `--writable-root` | `adlc harness install --harness codex --writable-root <path>` widens every Codex session's writable area to include that repo's `.git`. The gate does not need it: `root-is-worktree` passed. `writable-roots-repo` read `fail` at `.git/worktrees/wt/index.lock` on 2026-10-31; since 2026-11-17 it reads `pass` only because its commit runs under an allow, so it measures nothing about a commit inside the sandbox (real, both readings). An exec run refuses such a root and names its own, file by file, for its working copy |
| Trust step | without the `projects.<path>.trust_level` entry, `.codex/` is ignored |

**Declared residuals.** What no allowlist or prompt rule closes. They are declared, not chased:

- Matching is spelling-level.
- Allows that execute their arguments (`find -exec`, `awk system()`, `sed e`, `npx`, `npm run`/`exec`, `git rebase --exec`, `git fetch --upload-pack`) and `gh api` can reach a deny-tier command in a spelling the rule does not match.
- Semantic equivalents (`git restore`, `git checkout -f`, `git worktree remove --force`, `gcloud` deploys, `npm publish`) are outside the deny tier.
- Codex parses a chain of plain commands (`;`, `&&`) into its parts; a `$()` substitution or shell control flow is not matched.
- The `env-prefix` and `shell-opener` wrapper shapes stay `unverified`, and no REQ-664 result lifts an omission resting on them.
- A hook review pins the command in `.codex/hooks.json`, not the `.adlc/partials/` file it sources, so a change to a vendored partial runs under an approval already given.
- The dogfood notes record the prompt count (REQ-655 BR-14).
- The allowlist is not the gate: the sandbox is, and REQ-659's structural halt under the exec engine.
<!-- /harness-loss: codex -->

### Codex CLI under `/sprint --exec`

```bash
adlc harness install --exec --harness codex       # writes ~/.codex/rules/adlc-exec.rules (below)
adlc sprint-exec run --harness codex REQ-a REQ-b  # or /sprint --exec --harness codex REQ-a REQ-b
```

Each REQ gets one headless `codex exec` session in a linked worktree, under the approval protocol of "The `/sprint` exec engine" above: the model runs Phases 0 to 7 and stops at the merge gate, and the orchestrator merges, deploys and cleans up after an operator's `approve`. This section says what the engine does on Codex and what is lost there. Its source is the `exec:` block of `harness/codex.yml` (REQ-662, stage 1), and `tools/adlc/tests/test_exec_docs.py` holds the two equal.

**Probe status: `verified` for `codex-cli 0.166.0`, from `adlc harness probe codex` run at `2026-11-17T23:49:29Z`** (`.adlc/research/harness-probes/codex.json`). Probe readings: `git-write-worktree` `pass`, `git-write-main` `pass`, `trust-then-headless` `fail`, `session-start-context` `fail`, `stdin-prompt` `pass`, `fence-vs-allowlist` `fail`, `shell-timeout` `pass`, `ask-tier-deny` `pass`, `git-write-worktree/sandboxed-commit` `pass`. None of the three failures holds the adapter back. The block declares `context_delivery: prompt`, so of `trust-then-headless` only the `allowlist-loaded` half is required, and it reads `pass`; `session-start-context` is not required. `fence-vs-allowlist` is read from its `runner-prefix` variant, which reads `pass`; its three older variants measure fence rules the engine no longer renders. The engine recomputes this verdict from the result file in the toolkit install at every launch, resume and close-out, and in `approve` before the merge, so neither this line nor the yml's `status` is the verdict. It reads `unverified` whenever the installed `codex --version` is not `codex-cli 0.166.0`, and `adlc harness doctor` prints the same recomputation. The real launches and resumes of 2026-11-18, recorded in `.adlc/research/harness-probes/codex-exec-manual.md`, check what no probe measures, among them seven facts the rows below cite: a bare `#` in a command defeats a prefix allow; `codex exec` writes a lasting trust entry for the main repository by itself; the working copy's rule file and config load without any trust of yours; the sandbox's writable area includes the temp roots; a resume works from a different working copy than the launch; in a linked worktree the main checkout's `.codex/` is not read; and `codex` has no approval flag to pin.

| What | On Codex CLI under `--exec` |
|---|---|
| Launch | `codex exec --json --sandbox workspace-write -C <worktree> -o <file>`. The prompt arrives on stdin, with no positional prompt and no `-` (`stdin-prompt`'s `without-prompt-flag` variant). `--sandbox` pins the sandbox. `codex exec` has no approval flag (neither `codex --help` nor `codex exec --help` at 0.166.0 lists one), so approval cannot be pinned on the argv: it comes from the working copy's `.codex/config.toml`, which the engine renders (`approval_policy = "on-request"`). `--json` prints the event stream that carries the session id, and `-o` names a file in the run directory for the last message. The final argv must be this template with its placeholders filled and nothing else; an operator's `--harness-flag` may add only `--model`. `forbidden_flags` is a lint backstop to that check, and lists, beyond the engine-wide six, `--dangerously-bypass-approvals-and-sandbox`, `--dangerously-bypass-hook-trust`, `--approve-for-me`, `--full-auto`, `danger-full-access`, `--ask-for-approval never`, `--ignore-rules`, `--ignore-user-config`, `-c`, `--config`, `--profile`, `--enable`, `--disable`. |
| Output | One JSON event per line on stdout. The session id is the `thread_id` of the `thread.started` event, a complete stream ends with `turn.completed`, and the final message is read from the `-o` file. A stream without `turn.completed`, a line that is not JSON or an empty final message is a parse failure, recorded as `error` with the parser's message, never `ok`. Raw stdout and stderr stay in the run directory. |
| Resume | `codex exec resume --json -o <file> <session id> -`, run with the working copy as its directory and the follow-up prompt on stdin. It takes no `--sandbox` and no `-C`, so its sandbox and rules come from the working copy's rendered `.codex/`, which the engine re-renders and checks first. Measured on 2026-11-18: the resume continued the same session, and under it an allowed write left the sandbox, an un-allowed write did not, and a denied command was refused. The same held when the session was resumed from a second linked worktree, with its own render and trust entry, under that worktree's rules: the close-out's case. A run whose output carried no session id is reported at the halt as one that cannot resume, before approval is asked for; on Codex such a launch never reaches the halt, because the session-version guard (next rows) cannot read its record and ends it `failed`. |
| Close-out | After the merge, the engine resumes the session in a close-out working copy cut from the integration branch, with its own trust grant and revoke. `codex exec resume` takes no extra directory (the block declares no `add_dir_flag`), so the session cannot write the primary checkout's `pipeline-state.json`. The engine copies that file into the close-out working copy before the resume, the session edits it there, and the engine carries the changes back to the primary copy afterwards as data. It never takes `status`, `exec` or `approval` from the session's copy, nor `lessons`, `harness`, `validateAttempts` or `verify` where the primary copy already holds them. A copy that is a link, larger than 512 KiB, nested too deep to parse or not one JSON object counts as no record, and so the close-out fails. A surface or policy-folder change during the close-out session also fails the close-out, and its chore PR is not merged; the REQ's merge stands. |
| Session version | `exec.session_record` (REQ-738). After every launch, relaunch and close-out resume, once the harness has exited, the engine reads the version the session ran on from the session's own rollout and compares it with the version its verdict checked, the `codex --version` that gate read (stored as `exec.checkedVersion`). It finds the rollout only by the session id the launch's own `--json` stream reported (`thread.started`'s `thread_id`), as `~/.codex/sessions/YYYY/MM/DD/rollout-*-<id>.jsonl` under any date the launch's start or the read has in some time zone, and reads one line: the first record, `session_meta`, at most 1 MiB, whose `payload.id` must be that session and whose `payload.cli_version`, written `codex-cli <version>`, must equal the checked version. The id must match `^[A-Za-z0-9-]{1,64}$`, exactly one file may match, its real path must lie inside the sessions folder, it must be a regular file and not a link (opened without following one), and it must have been written at or after the launch started. A record absent at exit is looked for again for 2 s. The file is never written. A different version ends the run `failed` with a note naming `version-moved`, both versions, the launch and the session; a record that cannot be found or bound, a first line that is not the session's `session_meta`, a missing version, or a gate that read no version ends it `failed` with `version-unconfirmed` and the condition. Neither is left at the gate or `blocked` for an `answer`, and nothing relaunches; only a surviving straggler keeps the run `blocked`, with the version note added, and even then an `answer` is refused and a post-merge rebase does not touch it: end it with `adlc sprint-exec abort <REQ>` (BUG-319). The run record keeps the read as `exec.sessionVersion` (`exec.closeOutSessionVersion` for the close-out), with the `~`-relative record path, and the log as `session_version_read`. A `codex exec resume` writes no `session_meta` and no version (measured on codex-cli 0.166.0), so the close-out reads the record of the launch that created the session, in that launch's dated directory however many days the run waited at the gate, requires the resume to have appended to it and its own stream to name the same session, and fails the close-out on a mismatch before anything is pushed; the REQ's merge stands. **What it cannot see:** a resume whose own process ran on another version while the record stays as it was; and a session that rewrites its own record, which it can only from outside the sandbox (the exits, or a rule of yours that allows a write there). The guard catches Codex routing `codex exec` through another version, not a session working against it. **After a refusal**, make `codex --version` name the version the sessions run on (or re-run `adlc harness probe codex` for the version they do run on), then start the run again. |
| Exit codes | `0` → `ok`, `1` → `error`. Any other code is `error`, with the raw code kept. A run with no terminal claim whose stderr holds Codex's own refusal line, `rejected: policy forbids commands starting with`, is `denied`, and the REQ is `blocked`. Only the harness's stderr is read for that line, never the model's text. |
| Shell timeout and delegation | 125 s, verified: in `shell-timeout` a `sleep 125` in one shell call completed. A delegated `adlc-read` may take 120 s, so delegation is `supported` and the engine does not set `ADLC_DISABLE_DELEGATE`. |
| Working copy | `worktree`, a linked worktree under `.worktrees/` as on Claude. `git add` and `git commit` have no allow on Codex, so a session's commit runs inside the sandbox, on a line of its own or chained after anything else (REQ-726). The engine makes that work by naming, file by file, the paths a commit of that working copy writes as writable roots in its `.codex/config.toml` (`exec.sandbox_write`, ADR-1): the index, `HEAD`, logs and the other files a commit writes in the working copy's own administrative directory, the common object store, and the run's own branch ref and its reflog. It computes them from the working copy's own git directories and branch before each launch, relaunch, resume and close-out launch, and the bypass scan accepts exactly the roots it rendered there. Real: with exactly these roots and no git allow loaded, a `printf … && git add … && git commit …` line committed, so `git-write-worktree`'s `sandboxed-commit` variant reads `pass`, and `worktree` stands on that variant alone. Real: such a commit can print `error: Unable to create '…/packed-refs.lock': Operation not permitted`, or the same line for `AUTO_MERGE.lock`, and still exit 0 with the commit landed; the prompt of a run with the roots says that line is not a blocker, in place of BUG-291's line. Real: in a live launch a sandboxed write to each path a commit does not need failed: the repository's `config` and `config.worktree`, `hooks/`, `info/attributes`, `commondir`, `gitdir`, another working copy's index and the working copy's `.codex/` (TASK-303, row `bounds-denied`, 2026-12-02, codex-cli 0.166.0); a path not tried is not covered. **Where the roots cannot be set up**, the run keeps `git add` and `git commit` as exits, reason `write-outside`, and says why in one pre-flight line: the adapter declares no `exec.sandbox_write`, the branch ref is not one loose file (a packed ref), `commit.gpgsign` is true, an executable commit hook is in the hooks path (any hook a commit runs, `reference-transaction` and `post-index-change` among them), or a tracked file takes a filter whose `clean` or `process` program is configured (git-lfs writes under the common git directory; unverified inside the sandbox). Real: inside the sandbox a gpg-signed commit failed (gpg could not lock its home directory) and a pre-commit hook's write outside it was refused, so the fallback is needed there; an ssh-signed commit with a key file landed, so for ssh signing the fallback is conservative (TASK-303, rows `signed-commit` and `hook-writes-outside`). Its commits then leave the sandbox only on a line where every command has an allow, its prompt keeps BUG-291's line byte for byte, and its verdict reads `root-is-worktree`, whose commit runs under an allow. Each launch decides again from its own working copy, and the prompt it hands the session follows that launch's decision. A REQ that spans more than one repository is refused on Codex at the pre-flight, because the session has one working copy. |
| Routine tier (allowlisted) | The exec rule file, `.codex/rules/adlc-exec.rules` in the working copy, written for the run and never committed, holds one `prefix_rule(…, decision="allow")` for the fence runner by its absolute path and one for each exit, and no other allow (REQ-726 BR-8). The exits are `exec.exits`, each with its reason: `npm ci` and `npm install`, `network`; and, on a run whose commit roots cannot be set up, `git add` and `git commit`, `write-outside`. On Codex an allow is an exit from the sandbox: a line runs outside it only when every command on it has an allow (real: fact 8, LESSON-893). So every other routine command, reads, searches, tests, edits and the commit included, runs inside the sandbox on any line however it is chained, and the pre-flight's fidelity report gives each the `sandboxed` verdict, which one rule declares on an adapter whose sandbox holds what no rule matches (REQ-726 BR-11): it needs no `accepted_fidelity` entry, and a loss of any other kind still does. Inside the sandbox a command cannot write outside the working copy, the temp roots and the commit roots (real: fact 8's sandboxed fetch failed at `FETCH_HEAD`); that an install there fails for want of the network is unverified. `tools/adlc/tests/test_req726_outside_fence_commands.py` holds every command the exec text asks a session for outside a fence to one route, and has none left without one: the two that had none are dropped from the Codex text (residuals below). Four of them were a `git fetch` in prose, which in the sandbox has no network and cannot write `FETCH_HEAD` (real: fact 8), and which as an exit would run outside it on repository config a sandboxed command can write (REQ-726 BR-6): before each pipeline launch and relaunch the engine fetches `+refs/heads/<integrationBranch>:refs/remotes/origin/<integrationBranch>` from the primary path, and each other repo's own integration branch from that repo's path, with its own pinned git environment, and the prompt, and what `fence-run show` prints of the pipeline runner's blocker rule, say it did and tell the session not to fetch. A fetch that fails is logged `integration_fetch_failed`, and the launch goes on with the ref as it stands; that launch's prompt says the fetch failed and the ref may be stale (`fence-run show` still prints that it fetched). A prefix rule admits every argument after its tokens, so the exact entries widen: `npm ci`. A token prefix cannot name `-D`, `--force` or a `+refspec` at another position, and `wrapped-allow` reads `fail`, so these are omitted: `git branch`, `git push`, `git -C`. No rule admits a fence that sources a partial: every toolkit fence runs through the fence runner. A project that sets `sprint.exec.allow_extra` in `.adlc/config.yml` is refused on Codex: the block declares `matcher: none`, and with no model of how Codex matches a rule the engine cannot judge an extra allow against the deny tier. Remove the entries for a Codex run. |
| Deny tier | Rendered `decision="forbidden"`, in the working copy's rule file and in the user policy file (next row). It holds the deny tier of `templates/permissions.yml` and the engine's own denies (`engine_deny`), which are `az repos pr`, `git push --force-with-lease`, `git worktree remove`, `git worktree prune`, `rm -r`, `rm -fr`, `adlc sprint-exec approve`, `adlc sprint-exec reject`, `adlc sprint-exec answer`, `adlc sprint-exec abort`, `adlc sprint-exec reissue`, `adlc sprint-exec resume`, `adlc sprint-exec run`. `ask-tier-deny` reads `pass`: a `forbidden` rule refused its command with an allow for a shorter prefix loaded (`deny-under-allow`), and on the measured runs the user policy file alone refused a denied command. No deny-tier entry is `deny_unsupported` at this result. Claude's `engine_deny` has three glob entries this one leaves out (`git push origin +*`, `git -C * push --force`, `git -C * push -f`): a prefix rule reads `*` as itself, so each would deny nothing. No allow matches `git push` or `git -C`, so those spellings run inside the sandbox. A `forbidden` rule is defense in depth: the gate on a one-way move is the approval halt. |
| User policy file | `~/.codex/rules/adlc-exec.rules`, the toolkit's own file beside your rule files. It holds the deny tier and `engine_deny` as `forbidden`, and never an allow. `adlc harness install --exec --harness codex` writes it, whole and atomically, under a lock, and a run's pre-flight writes it the same way when you have not installed it. **It persists across runs and projects, and it applies to your own Codex use too.** Measured under `codex exec`: with this file alone, a deny-tier command was refused. Codex reads the same folder for interactive sessions, so expect a deny-tier move such as `gh pr merge` or `rm -rf`, and `adlc sprint-exec approve`, to be refused there too, in any project (not measured interactively). Run those from your own shell. The engine checks the folder against its last record of it at launch and at resume: a missing or changed toolkit file, or a file added to the folder since, refuses the run, and `adlc harness install --exec --harness codex` records the folder again after a change of yours. A change to the folder found when the harness exits blocks the run as a Rule B protocol violation and marks the engine's record of the folder, so every later run is refused until you have looked at the files and recorded the folder again with `adlc harness install --exec --harness codex`. After that, `adlc sprint-exec answer <REQ>`, given the run's answer token on standard input, relaunches the blocked run against the new record. A change found before a relaunch refuses that relaunch with the same advice, and marks nothing. It never edits your own rule files. |
| Trust | `trust_grant: user-config-entry`. Before each launch, the close-out's included, the engine appends one block, `[projects."<working copy>"]` with `trust_level = "trusted"`, to your user config `~/.codex/config.toml`, under a lock. It removes exactly that block when the harness exits, so none is held while a run waits for approval, and again through cleanup on failure, on abort and on the crash path. A revoke that could not finish stays recorded, and the next pre-flight or `resume` removes the entries of runs that have ended or are blocked, where no supervisor still answers for the run and no run still at work uses the same working copy. After each revoke the engine compares the file with how it found it and logs `trust_file_changed`, naming any `[projects]` table that appeared, so an entry Codex wrote by itself does not pass unnoticed. Every other byte of the file stays as it was, and an entry that already trusted the path is recorded `pre_existing` and left. The reason is measured: when no entry covers its directory, `codex exec` writes `[projects."<main repo root>"] trust_level = "trusted"` into the user config by itself and keeps it, so an unattended run would leave the whole repository trusted for your later sessions. With the engine's entry in place Codex wrote nothing, and after the revoke the file was byte-identical to before. The grant is not what makes the rules load: on the measured runs the rule file and the working copy's config took effect either way. No engine write touches `hooks.state` or any other hook review. While a REQ-664 probe's recovery marker exists the engine refuses to launch, because the probe edits the same file. |
| Config surfaces | `.codex/` in the working copy. On the measured runs, with no trust entry of yours, both the rule file and a working copy's own `.codex/config.toml` widening `writable_roots` took effect (Codex had trusted the project by itself), so the engine treats the directory as live. In a linked worktree Codex did not read the main checkout's `.codex/`, so the working copy's `.codex/` is the whole project layer for a run, and the main checkout's committed rules do not widen it. Before every launch and every resume the engine renders the directory whole: the exec rule file and the project render of `.codex/config.toml`, followed on a run with the commit roots by one `[sandbox_workspace_write]` table that names them (see the working-copy row), nothing else. `.codex/hooks.json` and the committed `.codex/rules/adlc.rules` are made absent, and a stray file is deleted. Every write refuses a symlink, a hardlink or a non-regular file at any path component. A mismatch found before a launch or resume is repaired and logged (`rule_file_rerendered`). One found when the harness exits is a `config_surface_violation`: a Rule B protocol violation that blocks the run, and so does a directory the engine cannot verify. You relaunch a blocked run with `answer`, which renders the directory again. A sandboxed command could not write the directory on the measured runs; an allowed one can. |
| Bypass keys | Scanned before every launch and resume. A key set to a value the toolkit's own render does not set refuses the run, and so does a file that cannot be parsed. In `~/.codex/config.toml`: `sandbox_mode`, `approval_policy`, `profile`, `sandbox_permissions`, `sandbox_workspace_write.writable_roots`, `sandbox_workspace_write.network_access`. In the working copy's `.codex/config.toml`: `profile`, `sandbox_permissions`, `sandbox_workspace_write.writable_roots`, `sandbox_workspace_write.network_access`. Its `sandbox_mode` and `approval_policy` are the engine's own render, which the surface checksum holds. `sandbox_permissions` is listed because it widens what the sandbox admits: `codex exec --help` gives `-c 'sandbox_permissions=["disk-full-read-access"]'` as its own example of an override. A `writable_roots` entry that `adlc harness install --harness codex --writable-root` wrote also refuses an exec run, which does not need it. In the working copy's config the scan accepts exactly the commit roots the engine last rendered there, and refuses another root beside them, those roots where none was rendered, and any root in the user config, the engine's own included (REQ-726 BR-7). The engine follows a multi-line array or string to its end, so one no longer refuses the run: an MCP server's `args` written one element per line reads. A listed key written as a multi-line array or string refuses the run as that key, naming its lines, even when it spells the value the toolkit's own render sets. A top-level inline table, a top-level dotted key, `[[array-of-tables]]`, an inline table that spans lines, and a string or array never closed refuse the run, with a message naming the line and what to write instead. |
| PR hygiene | No file the engine renders reaches the REQ's PR. A tracked one is restored from the blob recorded at launch, not from `HEAD`, before the final push and at cleanup; after the engine's own rebase of a held run, from the blob recorded at the relaunch. An untracked one is hidden through a per-worktree `core.excludesFile`. That needs git's `extensions.worktreeConfig`: **the pre-flight sets it to `true` in your repository's `.git/config` when it is absent, says so in one line, and leaves it set afterwards**, because other runs may depend on it. It refuses the run when the key is set `false`, when the repository sets `core.worktree` or is bare, or when the write fails. The shared `info/exclude` is never written. Tracked paths are also marked `skip-worktree`, which only hides them on a best-effort basis. The control is one gate at the halt: when the PR touches a rendered path or anything under `.codex/`, under any spelling, rename or letter case, `approve` is refused, and `--ack-gate-change` does not cover it. |
| Branch push | Through `fence-run`, not a rule (architecture ADR-9). A Codex prefix rule has no exact form: an allow for `git push -u origin <branch>` would also admit `<branch> --force`, so no `git push` allow is rendered, and an unmatched push runs inside the sandbox, which has no network. So Step 0's push is a `runner` fence on Codex. The runner runs exactly `git -C <worktree> push -u origin <branch>`, and only when `worktree` is the directory it was called from and `branch` is the branch checked out there, is a `feat/`, `fix/` or `chore/` branch, and carries the run's REQ id. The prompt says at that fence that a plain `git push` is refused on this harness and tells the model to re-run the runner line. Measured on 2026-11-18: the runner line, exactly as the prompt prints it, pushed the branch to a local bare origin. |
| ETHOS and hooks | `context_delivery: prompt`. Codex runs a project hook only after a person reviews it, keyed by its absolute path, and `codex exec` has no review step, so a working copy's hooks would be skipped silently. The engine makes `.codex/hooks.json` absent and puts ETHOS at the top of the prompt it builds. So the `session-record` sidecar is not written, and `/wrapup` finds the transcript by scanning Codex's session root (REQ-660). |
| Child environment | Passed through from your environment: `HOME`, `PATH`, `ADLC_HOME`, `ADLC_RUN_OUTCOMES_LOG`, `ADLC_TELEMETRY_LOG`, `ADLC_DISABLE_DELEGATE`, `ADLC_FORGE_MOCK`, `ADLC_FORGE_MOCK_STORE`, `ADLC_FORGE_MOCK_SCENARIO`, `ADLC_FORGE_MOCK_PROVIDER`, `SSH_AUTH_SOCK`, `GIT_SSH_COMMAND`, `XDG_CONFIG_HOME`, `TMPDIR`, `LANG`, `TERM`. The engine adds `ADLC_EXEC_RUN` (the REQ id), `ADLC_EXEC_RUN_TAG`, the child's forge credentials, and `ADLC_EXEC_UNMATCHED_DEFAULT=sandbox`, which makes `fence-run show` print a file with the prompt's sandbox wording; it chooses words only, never what runs. `CODEX_HOME` is not passed: the trust entry and the policy file are under `~/.codex`, and the run must read them there. No auth variable is needed, because a stored Codex login lives under `~/.codex`. The fence runner drops every `GIT_*` variable before it runs a fence, so `GIT_SSH_COMMAND` never reaches the branch push: if your push needs a custom ssh command, set it in your ssh config. |
| Nested runs | A launch, a dispatched operation or a resume started from inside a run is refused, by `ADLC_EXEC_RUN` in its environment and by its process ancestry, which still reaches a live exec process when the variable was cleared. A recorded process counts as live only while its run's harness or close-out is running and its start time still matches, so a reused process id refuses nobody. Where the caller's ancestry cannot be read at all, the launch is refused while any exec process is live. For `run`, the live runs are read from the state directory the caller's own environment names, so a process that also changes `HOME` or `XDG_STATE_HOME` is not caught by ancestry. `XDG_STATE_HOME` is deliberately not passed to the child, so where you set it, a nested `run` reads a different state directory even when the process changes nothing. A dispatched `approve` or `answer` is checked by the supervisor against its own records. For every dispatched operation the supervisor uses the caller's pid as the kernel reports it for the connection, never the pid the request claims, and when the kernel reports none it refuses every operation but `ping`, naming `dispatch_unverified_peer` (REQ-720). The straggler sweep kills only its own run's processes, matched by `ADLC_EXEC_RUN_TAG` (REQ-659's amendment of 2026-11-18). That process ancestry does not hold against a process that detaches, and what the approve and answer tokens do not close against one, are declared residuals below. |
| `--allow-unverified` | Not needed while the verdict reads `verified`. When it does not, `adlc sprint-exec run --allow-unverified` launches anyway, with a loud line on every launch naming the probes, and the ledger records the invocation that received the flag. It is read from the command line only, never from config, state or the environment. It applies only to launches made by the invocation that received it, so a later `answer` needs its own flag, and never to `approve`, which re-checks the verdict, as the merge does again when it runs: a run approved behind a hold is halted again if the verdict changed meanwhile. It bypasses nothing else. Under it, with `ask-tier-deny` not `pass`, every deny-tier entry counts as `deny_unsupported`, and a local destructive one refuses the run. |

**What is lost on Codex, against Claude.** The sandbox contains only what no rule matches, so the fence runner, every fence it runs and the exits reach your filesystem and network (the residuals below), and a command the exec text asks for that needs either and has no route fails in the sandbox with its own error. Approval cannot be pinned on the argv; it rests on the rendered config and the bypass scan. ETHOS reaches the model only in the prompt, and no session sidecar is written. `GIT_SSH_COMMAND` does not reach the branch push, and a user config with `writable_roots` refuses the run. A full pipeline has run under the engine on Codex, on 2026-11-19: launch to the gate, `answer` and `reject` with every fix in, and once, before the engine flipped a PR to ready, `approve`, the merge, the close-out and cleanup, all against the mock forge and a local origin (`.adlc/research/harness-probes/codex-exec-manual.md`, BUG-287). Not measured: a real forge, Phase 7's CI, or a push over the network.

<!-- exec-residuals: codex -->
**Declared residuals under `--exec` on Codex.** The allow and deny rules are defense in depth for the routine tier, never the gate (Rule B). The gate is REQ-659's structural halt: the approval ledger, the pinned merge, the trial merge, the local diff gates, the child credentials, branch protection and the exit checks. What no rule here closes is declared, not chased:

- **Matching is spelling-level.** A rule is a token prefix matched against the command as Codex parses it. A deny-tier command in another spelling, behind `$()`, inside shell control flow or after an env-assignment prefix matches no `forbidden` rule: it runs inside the sandbox when no allow matches it either, and outside when one does.
- **On Codex an allowed command runs outside the sandbox.** So do the fence runner and every fence it runs. The sandbox contains only commands no allow matches. The exec rule file allows the runner and the exits and nothing else (REQ-726 BR-8), so the commands that execute their arguments (`npx`, `npm run`, `find -exec`, `awk`, `git rebase -x`, `git fetch --upload-pack`, `gh api`) have no allow at exec and run inside the sandbox, with its limits, where on Claude, which has no sandbox, they run with your filesystem and network. The sandbox is not what stops a deny-tier move; the approval halt is.
- **The install exits run project code outside the sandbox.** `npm ci` and `npm install` are exits, reason `network`, because a fresh working copy cannot install without them. Both run the project's `package.json` scripts and read its `.npmrc`, which a sandboxed command can write, so while they are on the list a session that sets out to leave the sandbox can (REQ-726 BR-9, OQ-2). The sandbox bounds an accident, not a session that means to leave. No launch has run an install under the new rule file (unverified).
- **The fallback commit exits run project code outside the sandbox.** A run whose repository cannot take the commit roots keeps `git add` and `git commit` as exits (REQ-726 BR-3), and an allowed commit runs the repository's commit hooks, and the clean filters its files take, outside the sandbox. Where the hooks path lies in the working copy (husky's `.husky/`, or a `core.hooksPath` the project points there), a sandboxed command can rewrite a hook before the commit runs it, so while a run falls back a session that sets out to leave the sandbox can (REQ-726 BR-9). A run with the roots has no such exit. Reasoned from what an allow does on Codex, not measured for a hook (unverified).
- **The commit roots leave the object store and the run's own branch writable from inside the sandbox.** A sandboxed command can add objects to the common object store, and can also replace an object already there in place, add an alternate or drop in a pack, which git would then read in place of what a ref names. So on a harness that sandboxes what no rule matches (Codex) the engine records the store as each launch starts and holds it to that when the launch ends; a Claude run, which has no sandbox, gets no record and no check. A file there replaced, rewritten or removed, a change under `objects/info/`, or a new pack that `git verify-pack` refuses is a Rule B violation: at a pipeline launch's end it blocks the run and stops its tree; at the close-out's end it fails the close-out without stopping anything else, so no chore PR is pushed, the merge stands and the cleanup runs. The readings are chained: the one a clean exit check saw is kept, and the next launch, relaunch or close-out holds the store to it before it takes its own, so a change made between two launches (by a detached process the straggler sweep did not reach) is the same violation, found before anything starts; the engine's own rebase at `approve` holds the store to it too, and blocks the run before it rebases or pushes. The session's git, every fence's and the engine's own are pinned to repack nothing (`gc.auto=0`, `maintenance.auto=false`, `fetch.writeCommitGraph=false`), so a commit does not trip it. Your own `git maintenance` on the same repository is not pinned, so what it does there is tolerated: a loose object removed whose id still resolves in the store (packed, then `prune-packed`), a new pack that verifies, its `loose-<hash>` packs included, and a commit-graph or multi-pack-index written, rewritten or removed that `git commit-graph verify` or `git multi-pack-index verify` passes. A pack removed is not tolerated: a `git gc`, a `git repack -d` or the `incremental-repack` task's expiry on that repository during a run reads as a violation (REQ-726 Phase 5; fake: `tools/adlc/tests/test_req726_phase5.py`; no real launch has tried a replacement (unverified)). A sandboxed command can also move the run's own branch ref and its reflog, which an allowed `git reset` could do before. The working copy's `HEAD` is writable too, so a session can check out another branch there: the runner's branch check and the PR tie still refuse a fence on any branch but the run's own, and the engine's exit checks on the integration branch and the launch tip stay the control (REQ-726 BR-5, ADR-1). Real: in a live launch the only paths outside the working copy that a sandboxed command could write were the working copy's own `HEAD`, a file under its `logs/` and the object store; none of the nine others tried was, `packed-refs`, `refs/heads/main`, another working copy's branch ref and `logs/HEAD` included (TASK-303, row `bounds-other`). A path not tried is not covered (unverified).
- **Two commands the exec text asked for had no route, and on Codex it no longer asks for them** (REQ-726 BR-10, BUG-311; `DROPPED` in `tools/adlc/tests/test_req726_outside_fence_commands.py`, whose `OPEN` is now empty). Both predate REQ-726, and each is dropped by a sandbox rewrite (`exec_prompt.SANDBOX_PAIRS`) because nothing in an exec run reads what it made. Phase 4's early overlap gate had the session source `partials/trial-merge.sh` to run `adlc_trial_merge`, which no exec allow admits; the prompt now says to skip it, since the engine runs the authoritative trial merge in a detached worktree of its own before it merges, and rebases or holds the run on a conflict. What is lost is the early `blocked`: a conflict with a REQ ahead of it now surfaces at approval, after implementation. Step 0 recorded `prCreatedAt` from an `adlc_forge_pr_view` call no fence makes; the prompt now leaves it unset, since nothing reads it back (`/manifest` and the engine read `createdAt` from the forge). A solo `/proceed` and every Claude prompt keep both sentences (REQ-726 BR-22), so on Claude they still have no route: no allow there admits a sourced partial either, and the gate is best-effort. The four `git fetch` calls the text also asks for are the engine's (real: a fetch in the sandbox fails at `FETCH_HEAD`, fact 8): it fetches the integration branch before each pipeline launch and relaunch, and the text says so in their place. Real, once: in launch 15 the session ran no fetch of its own and used the engine's ref; one launch shows it can, not that it always does.
- **Your own Codex config applies to every exec run.** Your rule files in `~/.codex/rules/` and your user config `~/.codex/config.toml` are read by each exec session as by your own, and a command one of your rules allows runs outside the sandbox. The engine records your rule files for drift during a run, and scans the user config for the bypass keys above, but it does not judge what your rules allow.
- **The sandbox's writable area includes the temp roots** (`/tmp`, `$TMPDIR`) as well as the working copy: on the measured runs an un-allowed command wrote under `/private/tmp`.
- **Semantic equivalents are outside the deny tier:** `git restore` and `git checkout -f`, which have no allow at exec and run inside the sandbox, a `gcloud` deploy, `npm publish`.
- **`skip-worktree` hiding is defeatable:** `git add --sparse` and `git update-index --no-skip-worktree` undo it. The halt's exec-path gate is the control.
- **`rules_reload` is `unknown`, treated as live.** No probe measures whether Codex re-reads a rule file mid-session, so an edit to `.codex/` that an allowed command makes mid-run may take effect. The engine re-renders the directory before every launch and resume, and a change found when the harness exits blocks the run.
- **A fence run through `fence-run` is bounded by the reach audit** (REQ-682 ADR-7, `tools/adlc/tests/test_exec_reach.py`), **not by the allowlist or the sandbox.** Its git calls honour the repository's own config apart from the two pins, `core.fsmonitor` and `core.hooksPath`, which are defense in depth. The runner pins no more because the orchestrator's own ssh and credential pins would break your push credentials. Instead, under an exec run, it holds every fence to the launch record the engine writes before each launch, relaunch, resume and close-out launch, under the ADLC home, outside the working copy and the temp roots (REQ-726 ADR-6; real: inside a live Codex sandbox the home directory read unwritable, TASK-303 row `runner-home-inside`; a write to the record itself was not tried (unverified)): a call from a working copy whose git directory or common directory is not the recorded one, or from a repository built inside one, a call whose `worktree` (or any other path value the census confines to the working directory) names such a repository, and a call when a key that names a program or shapes a remote has changed since the run's first launch (`core.sshCommand`, a credential helper, `url.<base>.insteadOf`, `remote.origin.pushurl`, `remote.origin.push` and the rest of `launch_record.CONFIG_KEYS`), is refused with nothing run, naming the key (for a path, the argument). The runner reads those keys again with the git binary the engine read them with, the absolute path the record names, and with `git` on `PATH` only when the record names none or that path is no longer an executable file: another git reads its system config from another file, and a value from it would read as changed. Every launch keeps the first launch's record, so a key you change after it, a credential helper `gh auth setup-git` writes among them, is refused at every later fence too; the relaunch says so in one `NOTE:` line naming the key, and the run must be started over to take the change. On Codex the runner also refuses a record that lies under a temp root, a working copy or a commit root, and the pre-flight refuses a home directory or ADLC home there; on every harness the pre-flight refuses a home directory you cannot write, which the runner would read as a sandbox, answering 69 to every fence. What that leaves: a value the operator set before the first launch is honoured as before, a key outside that list is not compared, and the record is a file the runner trusts because a sandbox keeps the session from writing it, so on Claude, which has no sandbox, the check adds nothing. The runner holds the call to the record before the PR tie and again immediately before the fence, but a fence's git calls read the working copy's `.git` file as they run, and that file lies in the working copy: a session racing a rewrite of it during the fence's own run is not closed (real: a sandboxed write to that file failed in a live launch, TASK-303 row `bounds-denied`, and BR-6 does not let the rule rest on that). A session that sets out to leave the sandbox already can, through the install exits (REQ-726 BR-9). The refusals are measured on the fake only (`tools/adlc/tests/test_req726_runner.py`); no real launch has run one (unverified). The branch push is bound to the run's REQ id through `ADLC_EXEC_RUN`, which a command can clear for itself, so that binding adds to the directory and checked-out-branch checks and does not replace them.
- **An `--arg-file` is opened without following a symlink, and a hard link is not detected.** This holds on every harness. The runner opens the file from a handle on the working directory, one path component at a time, and refuses a symlink at any component, so no path is checked and then opened again. A symlink inside the working copy that points inside it was accepted and is now refused. Pass the file's own path instead. A hard link is not detected: making one to a file needs access that already lets the caller read that file.
- **The PR tie trusts the caller's forge selection.** This holds on every harness. The runner makes its PR read in the environment the fence gets, so the variables that pick which forge answers, `GH_REPO`, `ADLC_FORGE_REPO`, `ADLC_FORGE_PROVIDER_OVERRIDE` and the `ADLC_FORGE_MOCK*` variables, are the caller's. A session that sets one of them for the runner chooses which forge answers the tie, and the fence's own forge calls then go to the same place.
- **Every fence that takes a PR is held to the caller's PR, so a sibling repo's footprint is not published under `--exec`.** This holds on every harness. `/architect`'s footprint fence (`architect/SKILL.md`) was the one fence outside the tie: it took its PR number from `pipeline-state.json`, which the session writes. It now takes the number as a checked value (`prNumber`), like every other fence, and no table exempts a fence (BUG-288). The tie reads the PR of the directory the runner is called from, so a call made in the primary repo's working copy with a sibling's PR number is exit 65. A call made in a sibling's working copy cannot reach the spec, which lives in the primary: the runner refuses a `PRIMARY_WORKTREE` outside the calling directory (exit 65), and without one the fence finds no state file and skips. So a multi-repo run publishes the primary repo's footprint only, and `/manifest` sees no file overlap for its sibling PRs. Outside `--exec` the fence runs once per touched repo, from that repo's worktree. What the fence publishes is still the session's to choose: it reads the task files under the working copy's `.adlc/specs`, following a symlink the session puts there, so path-shaped lines of a file outside the working copy can reach the run's own PR body, and no other PR. That was so before this change.
- **The nested-launch refusal reads the caller's own state directory for `run`.** A process inside a run that clears `ADLC_EXEC_RUN` and points `HOME` or `XDG_STATE_HOME` elsewhere finds no live run to descend from. Where you set `XDG_STATE_HOME`, the process need not point anything elsewhere: the child is not given that variable, so a nested `run` already reads a different state directory. What it then starts is a separate engine with its own pre-flight and its own approval gate; it cannot approve the run it came from.
- **Process ancestry does not hold against a process that detaches.** A process the model starts can detach: re-parented, out of the process group and with the run variables cleared, it is found by neither the nested-launch guard nor the straggler sweep. It holds on Claude as well. What the answer token closes (REQ-720): one command from such a process, at a time of its choosing, no longer relaunches a blocked run, because `answer` needs the token the supervisor printed on its dashboard when the run blocked. That is all it closes. It does not put `answer` level with `approve`: an approve token taken by another process approves the plan you were approving, and an answer token taken by another process carries a reply that process wrote. What it does not close, for the approve token as for the answer token: (a) a process running as your user that outlives its run can signal the supervisor to stop, start one of its own with `resume`, and read that dashboard, which prints fresh approve and answer tokens; (b) under the `/sprint` skill the dashboard is the output of a background command in your session, which is a file the same user can read, where from a plain shell it is a terminal; (c) the approve token is on the client's command line for as long as the client runs, in every channel, and under the `/sprint` skill the answer token is in the command the harness runs, which is an argument of the shell the harness starts for it; the same user's `ps` shows both. Where the answer token sits under the `/sprint` skill is reasoned from how the harness runs a command, not measured. A token is spent by the first request that presents it, so a process that reads one there and sends first uses it: for `approve` it approves the plan you were approving, and for `answer` it relaunches the run with a reply it wrote, and your own command is then refused. From a plain shell the answer token is in no argument list; typed into an interactive shell, the printed line also goes to the shell's history file (zsh with `INC_APPEND_HISTORY` or `SHARE_HISTORY`, and bash with `history -a`, write it at once), and a copied line passes through the clipboard: the same user can read both. An `answer` refused for a reason other than the token leaves that token valid, so run `adlc sprint-exec reissue <REQ>` after one, or run `answer` in a terminal without the `echo` pipe and type the token at its prompt, which echoes nothing; (d) `reject` and `abort` take no token, so such a process can end a run, and the evidence is `abortedBy`, `abortedPid` and `abortedChannel` in the run record for `abort`, and `decidedBy`, `channel` and `callerPid` in the ledger for `reject`. Item (a) is measured by `test_a_detached_process_can_stop_the_supervisor_and_resume` in `tools/adlc/tests/test_req720_answer_token.py`: a process with the run variables cleared and outside the harness's ancestry stops the supervisor of a blocked run, runs `resume`, reads a token from that supervisor's stdout and relaunches the run with it. A later requirement that closes that route flips that test.
- **A runner line must keep its fence id quoted.** Codex matches no prefix rule against a command with a bare `#`, so a bare id runs the runner inside the sandbox, where its push fails. The engine prints the id quoted; REQ-664's `runner-prefix` probe does not exercise a `#`.
<!-- /exec-residuals: codex -->

### Antigravity CLI

The adapter is `harness/antigravity.yml` (REQ-658). Its facts are `agy` 1.4.12 as run on 2026-10-31, row by row in `.adlc/research/antigravity-compatibility.md`, from `adlc harness probe antigravity` and a set of recorded sessions. The render ran end to end against the real binary: ETHOS reached a session and a subagent, and the session sidecar recorded `harness=antigravity`. No lite REQ has been run end to end on `agy` yet, and that dogfood is the operator's to run.

```bash
./install.sh                                # builds the skills view
adlc harness install --harness antigravity  # renders ~/.gemini/config/agents/<name>.md and ~/.gemini/config/skills.json
```

Then run `/init --harness antigravity` (`/adlc:init --harness antigravity` on the plugin install) in a project. It writes `.agents/hooks.json` and `AGENTS.md`, and nothing runs `agy plugin`. `adlc harness render --harness antigravity --surface permissions` prints the rule set. No file in a repository supplies permissions, so that block goes in `~/.gemini/antigravity-cli/settings.json`, or `agy --settings <file>` for one session. Skills are slash commands under their bare names, such as `/proceed`. If you already have a `~/.gemini/config/skills.json`, install keeps it and prints the entry to add.

The toolkit has no Gemini CLI adapter. Gemini CLI is no longer available to individual accounts, Google moved them to Antigravity CLI, and the `gemini` row stays in `adlc harness detect` as it was. `gemini-extension.json` does not exist (REQ-665 BR-14).

**Nine skills are cut when you invoke them.** `agy` loads the first 24,000 bytes of a skill body and replaces the rest with `<truncated N bytes>`. The steps at the end of those skills do not reach the model, and nothing in the text says where the file is. Tell the model to read the whole `SKILL.md` before it starts.

<!-- harness-loss: antigravity -->
**What is lost on Antigravity CLI**

| What | On Antigravity CLI |
|---|---|
| Committed allowlist | no: no file in a repository supplies permissions (four candidate paths tested), so the rule set is printed for your own settings |
| Allowlist granularity | subcommand prefix (`token-prefix` in the adapter): `command(…)` is a word-by-word prefix, with no exact form, so `git config user.email`, `git config user.name`, `npm ci` and `pwd` take arguments |
| Deny-tier rendering | a hard `deny` in the printed block. It held headless, the model saw the refusal and carried on, and a person in a session cannot approve it: run a denied one-way move, `gh pr merge` included, from your own shell. It is user-level, so it applies in every project. Interactive is unverified |
| Shared-base fail-closed | `git push:*`, `git branch:*` and the `git -C` prefix are omitted and never restored, because a word prefix cannot name `--force`, `+refspec` or `-D` at any position, so each one prompts |
| Read-only reviewers | enforced: an agent's `tools:` list held on a recorded run, and a reviewer without Edit or Write has no tool for them |
| ETHOS in subagents | the ETHOS read line in every rendered agent, plus `SessionStart`, which fires again for a subagent's conversation and reached it on a recorded run. That needs the project's `.agents/hooks.json`, and an agent copy is user-level, so the read line stays |
| Subagent nesting depth | undocumented; the pipeline runner stays flat |
| `/sprint` workflow engine | unavailable |
| Transcript schema | `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript_full.jsonl`, reported by the hook payload; located, not parsed (REQ-660). `/wrapup` drafts from the conversation |
| Explicit skill invocation | `/name`, or by naming the skill in your prompt; a skill also activates from its description (recorded). No skill name collides with a slash command in `agy`'s reference, as read on 2026-10-31, and a built-in added later would shadow a skill of the same name |
| Headless deny status | a hard `deny` held in the `lone-deny` and `deny-under-allow` launches, but `ask-tier-deny` itself reads `unknown`: its `allow-only` controls ended early, so the probe's record is unverified. A re-run is owed |
| Fences, not commands | no rule matches a partial-sourcing fence, in any variant tried, because a compound line is judged part by part. `fence.partial-source` is omitted, so each fence prompts in a session and ends a headless run |
| `git -C` | omitted (see the shared-base row): every `git -C <path> <sub>` prompts |
| Skill body cap | a body past 24,000 bytes is cut when invoked. `agy` cuts `analyze`, `architect`, `bugfix`, `init`, `proceed`, `spec`, `sprint`, `template-drift` and `wrapup` |
| Skill companions | a skill's companion files, such as `proceed/phases-state.md`, sit outside the workspace. They prompt in a session, and a headless run ends at the first one, unless your settings allow `read_file(<toolkit root>)` |
| ETHOS after compaction | not re-injected: `agy` has no compaction event, and `SessionStart` is documented as once per session. Unverified |
| Headless exit status | `agy -p` ends at the first tool that would need a prompt, and exits 0 with an empty response and `status: SUCCESS`. Only a hard `deny` leaves the run going. Read stderr or `denied_actions` in the JSON, not the exit code. `3` is a run a hook terminated, `1` an error before the model, `2` a bad flag |
| Trust | `agy -p` loaded project hooks, skills and agents with no trust record, in a repository and in a linked worktree, so a `.agents/hooks.json` in a repository you open runs. The TUI's trust dialog is unverified |
| Default mode | the printed block carries no `agentMode`, because it is user-level and would auto-approve edits in every project. Pass `agy --mode accept-edits` for a session that should |
| Model tiers | `tier:` does not reach `agy`: an agent loads only with `inherit`, `flash` or `pro`, and no run showed what those resolve to, so `model:` is omitted and the session's model runs |
| Plugin route | none. `agy plugin install` on this repo loads no skill, no agent and no hook, and a native manifest names skills `adlc:..:<name>` and cannot pass `--strict` |
| `--dangerously-skip-permissions` | auto-approves every tool prompt. `agy`'s docs say deny rules apply in every mode, and no run tested that. Nothing in the toolkit passes it or sets an auto-approve mode, and your own use of it is outside the toolkit |
| Gemini CLI | no adapter: see above |

`unverified` in this table, and also: whether `agy` reads `~/.agents/skills`. The adapter does not depend on that.

**Declared residuals.** What no allowlist or deny rule closes. They are declared, not chased:

- Matching is spelling-level.
- Allows that execute their arguments (`find -exec`, `awk system()`, `sed e`, `npx`, `npm run`/`exec`, `git rebase --exec`, `git fetch --upload-pack`) and `gh api` can reach a deny-tier command in a spelling the rule does not match.
- Semantic equivalents (`git restore`, `git checkout -f`, `git worktree remove --force`, `gcloud` deploys, `npm publish`) are outside the deny tier.
- `agy` judges a compound line part by part, so `;`, `&&` and `$()` are parsed, and how far that goes is unverified.
- The `env-prefix` and `shell-opener` wrapper shapes stay `unverified`, and no REQ-664 result lifts an omission resting on them.
- The dogfood notes record the prompt count (REQ-658 BR-15).
- The allowlist is not the gate: REQ-659's structural halt is, under the exec engine.
<!-- /harness-loss: antigravity -->

### `ADLC_HOME`

The toolkit's machine state (the id counters and their locks, the reservations ledger, the machine config, the delegate venv, the skills view) lives under one directory, `ADLC_HOME`, which defaults to `~/.claude`. With it unset, every path is exactly where it has always been: nothing moves. Set it to an absolute path to keep the toolkit's state somewhere else:

```bash
ADLC_HOME="$HOME/.adlc" ./install.sh     # set it in your shell profile too, so every session sees it
```

`install.sh` then creates `skills`, `agents`, `adlc/config.yml` and the skills view under that directory, and still links `~/.claude/skills` and `~/.claude/agents` to the clone, because Claude Code reads those and every skill's shell falls back through `~/.claude/skills`. A set `ADLC_HOME` that is empty or relative is an error that names it; nothing falls back to `~/.claude` silently. `ADLC_CONFIG`, when set, still names the config file outright. That override is for a machine starting fresh there; to move an existing install, use `--migrate-home` below.

### Moving an existing home: `--migrate-home`

`install.sh --migrate-home <dir>` moves the toolkit's machine state out of `~/.claude` and `--back` reverses it. It is opt-in, and a plain `./install.sh` never migrates. Read the plan first:

```bash
./install.sh --migrate-home "$HOME/adlc-home" --dry-run    # every check and action; changes nothing
./install.sh --migrate-home "$HOME/adlc-home"              # do it
./install.sh --migrate-home "$HOME/adlc-home"              # run again: zero actions, or a repair
./install.sh --migrate-home --back                     # reverse it
./install.sh --migrate-home "$HOME/adlc-home" --prune-backup   # drop the backup
```

- **What moves**: the machine config, the three id counters, the reservations ledger, the delegate venv (rebuilt at the new home, which needs network access to the package index), the skills view and the launchd helper. `<dir>/skills` and `<dir>/agents` are created as links to the clone. The `~/bin` wrappers, the launchd plist, a harness `skills.json` that names the view, and `~/.agents/skills` are re-stamped to the new home.
- **What never moves**: `~/.claude/skills`, `~/.claude/agents`, `~/.claude/CLAUDE.md`, `~/.claude/settings.json`, `~/.claude/adlc/plugin-root`, the logs under `~/Library/Logs`, and anything under `~/.claude` the toolkit did not create.
- **What stays behind at the old paths**: a symlink at each counter and at the config, so anything reading the old path still sees the one value, and a file at each old lock path, so an out-of-date `id-alloc.sh` fails loud within its own five-second budget instead of allocating under a second lock. The ledger gets neither: every shipped reader refuses a symlinked ledger.
- **How a session finds the home**: `export ADLC_HOME="<dir>"` in the REQ-519 block of your login shell's rc file, and a pointer file, `~/.claude/.adlc-home`, for a session that never sourced it (a GUI-launched Claude Code, launchd, a `/bin/sh` fence). A set `ADLC_HOME` that disagrees with the pointer is refused everywhere, and a pointer naming a directory that does not exist is an error, never a fall-through to `~/.claude`.
- **When it refuses**: while a consumer repo's vendored partials are behind (run the `/template-drift` line it prints in that repo), when consumer currency cannot be proven, when an allocation lock is held, when `<dir>` holds anything that is not a toolkit home, when `ADLC_HOME` or the pointer names another home, while an earlier migration's backup is in the way, while a `harness probe` left a recovery marker, or when the venv cannot be rebuilt. Each refusal prints its evidence and a fix, and nothing on disk changes.
- **The backup**: `~/.claude/.adlc-home-backup-<time>/` holds a copy of every moved file and every stamped file. `--back` removes it, `--prune-backup` removes it, and nothing else does. A failed flip is undone from it before the command exits. `--back` works after a prune: it reads the live files.
- **Tested only in a sandbox so far**: no real migration has run on any machine. Two things are unverified until the first real run: that launchd reloads the restamped agent, and that `adlc-read` works through the rebuilt venv (REQ-663 AC-2). Run `--dry-run` first and keep the backup until `adlc doctor` passes.

`adlc doctor`'s `home-layout` check verifies the result end to end. After `--back`, open a new shell: one opened before it still exports the old `ADLC_HOME`.

Other install options:

```bash
./install.sh --dry-run           # print the action plan, change nothing
./install.sh --with-delegation   # also install the (opt-in) delegation CLIs
```

### Manual install (under the hood)

`./install.sh` is the supported path for the symlink route; this section documents what it does so you can reproduce it by hand or debug a failure. (`adlc doctor` checks each of these.) The `~/.claude/skills` and `~/.claude/agents` paths below are the symlink route's own; the plugin route uses neither.

```bash
# 1. Back up any existing directories (rename is safe and reversible)
[ -e ~/.claude/skills ] && mv ~/.claude/skills ~/.claude/skills.bak
[ -e ~/.claude/agents ] && mv ~/.claude/agents ~/.claude/agents.bak

# 2. Symlink to Claude Code's skills and agents directories.
#    Use ABSOLUTE paths so they resolve from any cwd.
TOOLKIT="$PWD"                       # run from the toolkit clone root
ln -sfn "$TOOLKIT" "$HOME/.claude/skills"
ln -sfn "$TOOLKIT/agents" "$HOME/.claude/agents"

# 3. Put the adlc CLI on your PATH (install.sh writes a shim in ~/bin).
#    Either add ~/bin to PATH, or run the CLI directly:
python3 "$TOOLKIT/tools/adlc/adlc.py" doctor

# 4. Verify
readlink ~/.claude/skills            # → absolute path to your adlc-toolkit clone
ls ~/.claude/skills/review/SKILL.md  # should resolve through the symlink

# 5. Optional: the skills-only view for the other harnesses (see above).
#    One link per skill directory, then the mount.
VIEW="$HOME/.claude/adlc/skills-view"
mkdir -p "$VIEW"
for d in "$TOOLKIT"/*/; do n=$(basename "$d"); [ -f "$TOOLKIT/$n/SKILL.md" ] && ln -sfn "$TOOLKIT/$n" "$VIEW/$n"; done
mkdir -p ~/.agents && [ ! -e ~/.agents/skills ] && ln -s "$VIEW" ~/.agents/skills
```

Git commands run from inside `~/.claude/skills/` transparently operate on the clone's `.git` directory, so you can use either path interchangeably. Delegation (the `tools/delegate/` CLIs) is a separate opt-in — `./install.sh --with-delegation` or run `tools/delegate/install.sh` directly.

### Trying the plugin from a clone

To test the plugin route from a checkout, add the clone as a local-path marketplace in a sandbox `HOME`, not your own: `claude plugin marketplace add ./` then `claude plugin install adlc@adlc-toolkit`. A local-path marketplace runs the plugin from the source directory rather than a cache copy, and `adlc doctor` recognises that as the plugin route. Releases are cut per [`RELEASING.md`](RELEASING.md).
