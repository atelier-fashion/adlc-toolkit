# REQ-752 — Architecture

## Approach

`tools/delegate/` is not one unit, so the exclusion has to be file by file. The architecture-mapper traced the imports:

| Class | Files | Why |
|---|---|---|
| Ships: needed when delegation is off | `skill-flag.sh`, `emit-telemetry.sh`, `check-delegation.sh`, `check-run-outcomes.sh`, `emit-run-outcome.sh`, `run_outcome.py`, `cross_family.py`, `model_family.py`, `arbiter.py`, `spec_attack.py`, `innovate.py`, `innovate_gate.py`, `_machine_config.py` | Telemetry and run outcomes for every skill. The cross-family partial needs `cross_family.py` present to record `skipped`: without it, the partial records nothing and prints "not run". `_machine_config.py` is loaded by `tools/adlc/forge_config.py` and `lane_check.py`. None of these reaches a model endpoint |
| Leaves: delegate-only | `adlc-read`, `adlc-write`, `_common.py`, `extract-chat`, `README.md`, `install.sh`, `requirements.txt`, `claude-md-routing.txt`, `claude-md-routing.txt.sha256`, `delegate-launchctl-setenv.sh.in`, `com.adlc-toolkit.delegate-setenv.plist.in` | `_common.py` holds the OpenAI client and the provider resolution. The CLIs import it. The rest is its installer, its docs and its key plumbing |

Without the CLIs, `partials/delegate-gate.sh` returns 2 (`no-binary`). Every caller already has a branch for that, so most skills degrade cleanly. Three shipped consumers outside `tools/delegate/` still name the excluded files, and each needs a clean "not in this build" path:
- `tools/adlc/checks.py`, `adlc doctor`'s delegate check. It runs `_common.parse_delegate_config` in a subprocess and reads `requirements.txt` for the pin.
- `tools/adlc/exec_safety.py`, whose `INSTALL_FILES` lists `adlc-read` and `_common.py`.
- `tools/adlc/harness_render.py` and `home_layout.py`, which name the delegation commands. These run only on the symlink route.

The config text the SessionStart hook scaffolds is pinned byte for byte to `install.sh` (`tools/adlc/tests/test_config_scaffold_parity.py`), and BR-5 keeps the symlink route unchanged. So the directory text is produced at build time (ADR-3).

## Key decisions

### ADR-1: Exclude delegate-only files by name, not the folder

**Decision.** `EXCLUDE` in `tools/plugin-dist/build.py` gains one anchored entry per file in the delegate-only class above. It does not exclude `^tools/delegate/`. A test pins both lists: every delegate-only file is absent from the build, and every file in the ships class is present.

**Rationale.** Excluding the folder would remove telemetry and run-outcome recording from every skill, which BR-3 forbids. Naming files means a new delegate file ships until someone classifies it, but the host guard (ADR-4) fails a build that ships a new endpoint client, so that gap can't stay silent.

### ADR-2: A build without delegation is a supported state on main, not only in the build

**Decision.** On main, `checks.py`'s delegate check and `exec_safety.py`'s install manifest treat a missing `_common.py`, `adlc-read` or `requirements.txt` as "delegation is not part of this install". `adlc doctor` prints one info line and no failure. The exec-engine manifest skips delegate entries it can't find instead of refusing to launch. Their tests gain a case with those files removed.

**Rationale.** A build-time patch of Python code would be a second program nobody runs on main. A missing CLI is already the plugin route's normal state (REQ-669 BR-7), so making it explicit on main is honest and testable.

### ADR-3: The directory scaffold text is a build-time transform, anchored and counted

**Decision.** `build.py` gets one transform: an exact, multi-line replacement of the scaffold's comment lines in the built `scripts/session-start.sh`. It runs only if the old text occurs exactly once, and fails the build otherwise. The new text says delegation isn't part of this install and points to the repository. It keeps `delegate:` and `  enabled: false` byte for byte. `adlc doctor` on a directory install reads the transformed hook, so `_config_scaffold` stays consistent.

**Rationale.** The text on main stays byte-identical, so every parity pin holds and the symlink route is untouched (BR-5). Counting the match turns a future edit to the scaffold into a build failure, not a silent no-op.

### ADR-4: The guard targets what the scanner pairs: a provider host, or an excluded file

**Decision.** REQ-752 adds the following to the `scan-guard-patterns` file from REQ-751 ADR-3:
- The delegate provider hosts (`api.moonshot.ai`, `platform.moonshot.ai`).
- Each delegate-only file name, in a form that a reference to it would contain.

A key-env name (`MOONSHOT_API_KEY`, `KIMI_API_KEY`, `ADLC_DELEGATE_API_KEY_ENV`) fails the build only in a file that also names a remote host. Shipped files that name a key only to refuse or redact it don't fail: `partials/delegate-gate.sh`, `partials/delegate-gate.md`, `partials/intake.sh`, `proceed/SKILL.md` and `_machine_config.py`. The REQ's BR-6 wording is amended to match (spec amendment, see the requirement).

**Rationale.** The portal's credential rule fires on a host and a credential in the same file. A blanket ban on key names would force rewording redaction and gate code whose purpose is to recognize those names, which is behavior churn with no scanner benefit. Pairing mirrors the rule the scanner applies.

### ADR-5: Docs state the difference once

**Decision.** `README.md`'s install section, which is shipped, says the Claude directory install has no delegation and links to the repository's symlink install. `RELEASING.md` step 8 says the same. `tools/delegate/README.md` stays on main and is excluded from the build. The README's install commands stay byte-identical, because `test_manifest_parity.py`, `test_newcomer_docs.py` and `space/build.mjs` read them.

## Shared Contracts

| name | kind | values | producers | consumers |
|------|------|--------|-----------|-----------|
| `delegate-only-files` | enum | `adlc-read`, `adlc-write`, `_common.py`, `extract-chat`, `README.md`, `install.sh`, `requirements.txt`, `claude-md-routing.txt`, `claude-md-routing.txt.sha256`, `delegate-launchctl-setenv.sh.in`, `com.adlc-toolkit.delegate-setenv.plist.in` | TASK-457 | TASK-458, TASK-459 |
| `delegation-absent-line` | token | `delegation is not part of this install` | TASK-458 | TASK-459, TASK-460 |

From REQ-751, already on main when this REQ starts (Sequencing): `tools/plugin-dist/scan_guard.json`, the exclusion-closure check in `build.py`, and `publish.sh --branch`.

## Lessons applied

- LESSON-008: delegation stays fail-closed. The gate may veto but never grant, and removing the binary only moves callers to the veto branch.
- LESSON-949: grep the whole built tree for the excluded names, and test that each guard fails when the text comes back.

## Files

- `tools/plugin-dist/build.py`
- `tools/plugin-dist/tests/test_plugin_dist_build.py`
- `tools/adlc/checks.py`
- `tools/adlc/exec_safety.py`
- `tools/adlc/tests/test_checks.py`
- `tools/adlc/tests/test_exec_safety.py`
- `partials/tests/cross-family-review.test.sh`
- `analyze/SKILL.md`
- `wrapup/SKILL.md`
- `harness/claude/exec-fence-census.json`
- `tools/plugin-dist/scan_guard.json`
- `tools/plugin-dist/tests/test_scan_guard.py`
- `README.md`
- `RELEASING.md`
- `docs/directory-submission.md`
