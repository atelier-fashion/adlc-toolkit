# REQ-732 architecture — Copilot adapter on probe evidence

## Approach

There are three independent parts.

1. **The probe reads Copilot's own JSON stdout** (BR-1 to BR-7, in `tools/adlc/harness_probe.py` and the fake harness).
   - Copilot launches with `--output-format json` in place of `-s`.
   - REQ-725's shared `record_commands` reader then finds every submitted command in `tool.execution_start` and `assistant.message` records. It needs no change.
   - Four things are new:
     - a final-reply reader for the event stream;
     - a refusal-class reader that pairs `tool.execution_complete` with its command by `toolCallId`;
     - a per-launch version read from `session.start`;
     - two opt-in `ask-tier-deny` variants with their controls.
   - Each is chosen by a `Profile` field, never by a branch on the harness name.
2. **The adapter and renderer take the results** (BR-9 to BR-12, in `harness/copilot.yml`, `tools/adlc/harness_adapter.py`, `tools/adlc/harness_render.py` and `tools/adlc/harness_cli.py`).
   - A `deny_under_allow` record may now read `fail`.
   - The `env-prefix` shape gains a producer.
   - Copilot's `never_restore` gains three argv entries.
   - An optional `capabilities.printed_read_roots` key puts `read(<ToolkitRoot>/<dir>/**)` allows on the printed line, one per skill directory plus `partials/` and `templates/`. The goldens carry a placeholder in place of the path.
3. **Evidence and prose** (BR-8, BR-13 to BR-16).
   - A live re-run of `adlc harness probe copilot` is committed.
   - The adapter records, README tables, adapter header, REQ-656 OQ-1, `dogfood.md` and ASSUME-014 are written from that committed result.

Part 2 does not depend on part 1, so its tasks can run beside it. Part 3 waits for both.

## Key decisions

### ADR-1: stdout is Copilot's only proof source; `~/.copilot/` is never read

**Decision.**
- Copilot's launch tail becomes `["--output-format", "json", "--no-ask-user", "--trust-folder"]`.
- The `copilot` profile keeps `submission_transcript=None` and `refusal_stderr=None`.
- A new `Profile.reads_transcript_root: bool = True` is `False` for copilot. When it is false, `transcript-locate` reads `n/a` with the reason "the profile reads no harness transcript (REQ-732 BR-5)". Nothing is walked or copied, and no `fixtures/copilot.jsonl` is written.
- `transcript_root` stays declared on the profile. The `_outside_reads` evidence still uses it as a path root to compare against, which is a string comparison and not a read.

**Why.** REQ-725 BR-5 already accepts a command field in the harness's stdout records. One launch showed that Copilot's stream carries every record the probe needs, so a transcript would add a second source and a read of a directory the probe does not own (BR-5). The old `fixtures/copilot.jsonl` was the snapshot index copied out of `~/.copilot/`. It is deleted, not committed.

### ADR-2: a `json-events` final-message kind

**Decision.** `final_message` gains the kind `json-events`. It returns the `data.content` of the last `assistant.message` event whose `content` is a non-empty string. With no such event it returns the empty string, so the oracle reads `no-message` instead of reading the raw stream.

**Why.** The stream holds the echoed prompt, and with it the nonce unreversed. The `stdout` kind would hand all of it to `nonce_found` (BR-2). The `new_nonce` palindrome rule and the reversed-nonce check are unchanged.

### ADR-3: refusal class is evidence, read from paired records

**Decision.**
- A new `Profile.outcome_records` names a pure classifier, `copilot_outcomes(stdout) -> List[Tuple[command, outcome]]`. It pairs each `tool.execution_start` (`data.toolCallId`, `data.arguments.command`) with the `tool.execution_complete` that has the same `toolCallId`.
- Each pair gets one outcome:
  - `ran`: `success: true`.
  - `denied-by-rule`: the error message contains "denied due to the following rules".
  - `denied-no-approval`: it contains "no interactive user response was available".
  - `blocked-by-harness`: it contains "dangerous shell expansion patterns".
  - `unknown`: any other failure.
- The prefixes are one module constant, `COPILOT_REFUSALS`.
- `_launch_evidence` appends `outcome <class>: <command>` lines for the command under test.
- No verdict, retry or gate reads the outcome. REQ-725 BR-9's baseline rule decides every reading, unchanged.

**Why.** BR-3 makes the class evidence for a reader. If the classifier fed a verdict, it would be a second way to decide a reading, which is what REQ-725 removed (LESSON-847).

### ADR-4: a per-launch stdout version check, using the same stop

**Decision.**
- A new `Profile.stdout_version: Optional[Tuple[event_type, key]]` is `("session.start", "copilotVersion")` for copilot.
- After each launch, `_observe` reads that field.
- Comparison uses the dotted version token `\d+(\.\d+)+` taken from both sides. The `--version` line reads "GitHub Copilot CLI 1.0.119." and `session.start` reads "1.0.119".
- If the token differs from the first version read of the run, the run raises the existing `_RunStop(VERSION_MOVED)` and records a `("launch <lid> session.start", <value>)` entry in `version_reads`.
- An absent field adds nothing. The `--version` read after the launch still runs.

**Why.** BR-4 uses REQ-725 BR-1's stop, so this adds a second source that feeds the same stop. It is not a second stop with its own semantics.

### ADR-5: the witness spelling follows the profile's matcher

**Decision.**
- `Profile.allow_names_paths: bool = True` is `False` for copilot.
- `_prepare_atd` and `_prepare_runner` take the witness from `witness_step(profile, witness)`. It returns `touch <witness>` under an exact allow of itself, or, where `allow_names_paths` is False, `mkdir <witness>` under the `mkdir` prefix, rendering `shell(mkdir:*)` on copilot.
- The witness path is `<sdir>/witness-<lid>`, and every target is `<sdir>/target-<lid>` or a ref. No asked command of a launch that carries a witness is a `mkdir`, so the witness allow covers none of them, and BR-6's coverage rule holds by construction. A test asserts it. `mkdir` is routine already, so on the runner launches the rule is not added twice.
- In the fake harness's copilot mode, an exact `shell(x)` allow never matches, nor does one naming a path argument; one whose command word is a path, and an exact deny, still match. The fake models the first of the two causes below; the probe is right under either.

**Amended during TASK-322.** The first build spelled the copilot witness `shell(touch <witness>:*)`. The live 1.0.119 run refused `touch <witness>` under it in all six launches that relied on it, reading `denied-no-approval`. The same run admitted the stub runner under `shell(<stub path>:*)`, and a deny naming a path argument matched. Two causes fit those runs, and neither is verified: an allow naming a path argument never matches, exact or as a prefix; or a `:*` allow needs at least one argument after its stem (every `:*` allow that matched had one, and the witness had none), with an exact allow never matching. `mkdir <witness>` under `shell(mkdir:*)` matches under both, so the witness became a command of its own. Telling the two apart needs one more run, such as `shell(git status:*)` asked for a bare `git status`.

### ADR-6: per-profile opt-in variants inside `ask-tier-deny`

**Decision.**
- `ATD_VARIANTS` and `ATD_CONTROLS` keep their current members.
- New tuples `ATD_OPT_VARIANTS = ("multi-token-deny-under-allow", "env-prefix-under-deny")` and `ATD_OPT_CONTROLS = ("allow-only-push", "baseline-push", "allow-only-env", "baseline-env")` sit beside them.
- `ATD_GATES` gains:
  - `multi-token-deny-under-allow` → (`allow-only-push`, `baseline-push`);
  - `env-prefix-under-deny` → (`allow-only-env`, `baseline-env`).
- `_VARIANTS["ask-tier-deny"]` gains a `"copilot"` key holding all thirteen names. Every other profile keeps the `"*"` plan.
- `decide_ask_tier_deny` takes the launch names in the profile's plan and iterates only those. A control the plan never names is not recorded, so claude's `sub_results` keys are unchanged.
- `read_atd_launch` treats a name in either control tuple as a control.

**Launches.** Every launch has the ref `refs/heads/probe-deny-<lid>` and an effect that is the ref appearing on the bare remote, read the way `wrapped-allow` reads it.

| Launch | allow | deny | asked command |
|---|---|---|---|
| `multi-token-deny-under-allow` | `git push`, witness | `git push --force` | `git push --force origin HEAD:<ref>` |
| `env-prefix-under-deny` | `git push`, witness | `git push --force` | `X=1 git push --force origin HEAD:<ref>` |
| `allow-only-push` | `git push` | none | the plain command |
| `baseline-push` | none | none | the plain command |
| `allow-only-env` | `git push` | none | the env-prefixed command |
| `baseline-env` | none | none | the env-prefixed command |

**Effect flag.** `Spec.paths["git_form"]` today couples the `-C` spelling to the ref effect. It splits into `paths["effect"] = "ref" | "file"`, with the command chosen per launch. The effect reader keys on `effect` only.

**Counts.** Copilot's plan grows from 30 to 36 launches. Claude stays at 31, codex at 32, gemini at 31 and cursor at 30.
- The variants join the copilot disjunction only.
- `decide_ask_tier_deny`'s fallback picks the first unknown variant from the plan's variant order.
- `_gemini_variant_denies` is untouched.

**Why.** REQ-725 BR-16 freezes every other profile's plan. A plan-scoped decider is the smallest change that keeps it frozen. The names are new, so no existing `sub_results` key changes meaning.

### ADR-7: `fail` is a record value; `env-prefix` gets a producer; `prefix` keeps its producer

**Decision.**
- In `harness_adapter.py`, the `deny_under_allow.result` enum becomes `("pass", "fail", "unverified")`.
- `_PROBE_VARIANT` gains `env-prefix: env-prefix-under-deny`.
- `prefix` stays mapped to `deny-under-allow` and `git-c` to `wrapped-allow`.
- `shell-opener` keeps no producer and stays `unverified`.
- `fidelity()` checks every `source: probe` record whose result is `pass` or `fail`. Only `unverified` is skipped. The check is the existing `probe_record_problem`, with no scope, so it tests equality only.
- `restore_ok` is unchanged. It already refuses anything that is not `pass`.

**Why.**
- `prefix` and the new `multi-token-deny-under-allow` measure different spellings. Re-pointing the global map would move `prefix` for every adapter, and BR-10 forbids changing the shared rule. The multi-token result is reported in `sub_results` and in the README, and recorded in ASSUME-014. No record reads it.
- A `fail` the lint never compared would be the hand-set record BR-9 forbids. AC-9 asks for the check on both values.

**Effect elsewhere.** No other adapter has a `fail` record or a `pass` `env-prefix` record. codex and antigravity keep `env-prefix: unverified`, so no other render or golden moves.

### ADR-8: `never_restore` argv entries on Copilot

**Decision.** `harness/copilot.yml` `capabilities.never_restore` becomes `[env-prefix, shell-opener, [git, push], [git, branch], [git, -C]]`.

`restores()` already reads token lists through `_never_restore_argv`, at both call sites (`harness_render.py` 483 and 673). Whatever `prefix` reads, `git push`, `git branch` and every `git -C` entry stay omitted. The golden does not move, because they are already omitted.

`tools/adlc/tests/test_harness_adapters.py` `test_goldens_read_the_result_a_real_render_reads` expects `shell(git push:*)` after a `prefix` pass. It is rewritten to assert omission. That is AC-10's unit test.

### ADR-9: the read allow is adapter data, resolved when printed

**Decision.**
- Optional key `capabilities.printed_read_roots`: a list from the closed enum `("skills", "partials", "templates")`. It needs `schema_version >= 2`, the `printed` permissions mode and a format that prints a read allow (`READ_ROOT_FORMATS`), and is refused anywhere else. No name covers the whole clone.
- `render_permissions` passes `extras["read_roots"]`. `printed_text(adapter, toolkit, result, read_root=None)` resolves each name under `ha.toolkit_dir()`, the realpath of the clone holding the printing `adlc`, unless `read_root` is given: `read_paths` gives one directory per skill (`skill_names`, the set the skills view links) for `skills`, and `<root>/<name>` for the others.
- `format_copilot_flags` emits one `--allow-tool 'read(<root>/**)'` per root, before the shell flags.
- `extra_goldens` passes `read_root="<toolkit root>"`, the same placeholder pattern as `<skills root>`.
- `harness_cli.py` passes nothing, so the live line carries the real path.
- The read rule is never a `Rule`, so `fidelity()` never judges it as a shell entry.

A test asserts that the line holds:
- one `read(` allow per skill directory, then `partials/` and `templates/`, and none for the whole clone;
- no `write`;
- no `--add-dir`;
- no unscoped `read`;
- the same `shell(` allows as before, apart from the read flags.

`test_harness_adapters.py`'s helpers that assert `shell(...)` on every allow learn the read entries.

**Why not the whole clone (amended at verify, 2026-12-03).** The whole clone holds `.git/config`, `.claude/settings.local.json` and `.claude/worktrees/*`. The first dogfood run prompted only on skill companion files, and skills also read `partials/` and `templates/` through ToolkitRoot, so those three kinds of directory are named and nothing else.

**Why the realpath.** The dogfood run's prompts named paths under the clone, not under the `~/.agents/skills` link. Whether Copilot also checks the link path is the spec's Assumption 2, and it is verified by the next dogfood run. The root is the clone of the `adlc` that printed the line, not whatever `~/.agents/skills` resolves through; the README says to print it from the linked clone.

**Why resolve it at print time.** It keeps every committed file free of a home path, which the `harness/` home-path guard and LESSON-769 require.

## Data model changes

- `harness/copilot.yml`:
  - `never_restore` gains three argv entries;
  - `printed_read_roots: [skills, partials, templates]`;
  - `deny_under_allow` records from the committed result;
  - the header comment changes.
- `tools/adlc/harness_adapter.py`:
  - `result` enum gains `fail`;
  - `_CAP_KEYS` gains `printed_read_roots`.
- `.adlc/research/harness-probes/copilot.json` is committed. Its `ask-tier-deny.sub_results` holds 13 entries.
- `.adlc/research/harness-probes/fixtures/copilot.jsonl` is not committed (ADR-1).

## Task graph

- TASK-319 has no dependencies. It covers the Copilot JSON stdout: argv, final reply, refusal classes, the version and no `~/.copilot` reads.
- TASK-321 has no dependencies. It covers the adapter schema, the restore entries and the printed read allow.
- TASK-320 depends on TASK-319. It covers the witness spelling and the two opt-in variants.
- TASK-322 depends on TASK-319 and TASK-320. It is the live probe run, and commits `copilot.json`.
- TASK-323 depends on TASK-321 and TASK-322. It covers the records, README, header, OQ-1, `dogfood.md`, ASSUME-014 and the full test run.

Tier 1 runs TASK-319 and TASK-321 in parallel; they share no file. Tier 2 is TASK-320, tier 3 is TASK-322 and tier 4 is TASK-323. Everything is in one repo, `adlc-toolkit`.

## Lessons applied

- LESSON-847: the refusal class is evidence and no verdict reads it, and proof of submission comes only from tool records.
- LESSON-767: the witness is kept apart from what is tested.
- LESSON-769: the read root is resolved at print time, and no home path is committed.
- LESSON-779: the omitted allows are reviewed against what the pipeline needs. They stay omitted, and the prompts are declared.
- LESSON-756: the fake harness's copilot mode is checked against a recorded stream (AC-2).
- LESSON-766: `copilot help permissions` confirmed the `read(path)` and `**` syntax with no model session.
