# Architecture — REQ-662 stage 1: the Codex exec adapter and the shared exec parts

This is the design for **stage 1** of REQ-662 (Amendments, 2026-11-17). Later stages (Antigravity, Cursor, Copilot) get their own `/architect` pass, each from that harness's probe result.

## Where it lands

The exec engine (REQ-659) is a program, `tools/adlc/sprint_exec.py`, driven by one adapter block, `exec:` in `harness/<name>.yml`. Only `harness/claude.yml` has a real block today. The engine is built around Claude in about ten places, so stage 1 is a widening of the engine as much as a new adapter file.

| What Claude does | What Codex does | Where the engine assumes Claude today |
|---|---|---|
| Rules travel as flags (`--allowedTools`) | Rules are files: `.codex/rules/*.rules`, working copy and user level | `exec_adapter.launch_argv`, `settings_document` |
| One JSON result object on stdout | JSONL events on stdout; the last message in the `-o` file | `exec_adapter.parse_result` |
| Trust is not needed per run | `[projects."<path>"]` in the user config, per run | `sprint_exec.preflight` refuses any grant but `none` |
| Config is isolated by flags | `.codex/` in the working copy is read once the folder is trusted | `config_isolation` only |
| `--resume <id>` flag | `codex exec resume <id>`, with no `--sandbox` and no `-C` | `resume_flag` |
| The matcher is modelled (`exec_matcher`) | No pinned matcher | `vet_extra`, the census's `direct` route |

Nothing in `tools/adlc` may branch on a harness name (conventions, "Harness adapters are data"). Every difference above becomes an adapter field.

Files, by layer:

- **Adapter data:** `harness/claude.yml` (migration), `harness/codex.yml` (the block, and its stale facts), `harness/codex/exec-fence-census.json` (new), `harness/codex/rendered/*` if a render changes.
- **Loader:** `tools/adlc/harness_adapter.py` (`_exec_block`, schema 2).
- **Engine:** `exec_adapter.py`, `sprint_exec.py`, `exec_safety.py`, `exec_gates.py`, `exec_ledger.py`, and three new modules: `exec_verify.py` (BR-11), `exec_trust.py` (BR-5), `exec_surfaces.py` (BR-4, BR-15, BR-16, BR-17).
- **Renderer:** `harness_render.py` (the exec-scope file render).
- **Fences:** `fence_census.py`, `fence_run.py`, `exec_prompt.py`.
- **Doctor and CLI:** `harness_doctor.py`, `harness_cli.py` (`install --exec`).
- **Lints:** `tools/lint-skills/check.py` (`exec-no-bypass`, `exit-class-vocabulary`).
- **Fake and tests:** `tools/adlc/tests/fake_harness/exec_harness.py`, `exec_helpers.py`, the `test_exec_*.py` modules.
- **Docs:** `README.md`, `harness/codex/README.md`, `tools/adlc/README.md`, `.adlc/context/architecture.md`, `CHANGELOG.md`, `sprint/references/exec-engine.md`.

## Decisions

### ADR-1: exec schema 2 keeps schema 1's keys and adds the ExecBlock's

`EXEC_SCHEMA_VERSION` becomes 2. The loader refuses version 1 and any unknown version.

- **Keys that keep their name and meaning:** `launch`, `allow_flag`, `deny_flag`, `add_dir_flag`, `shell_rule`, `shell_rule_exact`, `allow_tools`, `file_rules`, `fence_runner`, `allow_extra_exact`, `engine_deny`, `forbidden_flags`, `exit_codes`, `env_passthrough`, `auth_env`, `config_isolation`, `config_isolation_help`, `settings_keys`, `sandbox_refuse`, `residuals`, `trust_grant`, `trust_notice`.
- **Keys that change shape, as the ExecBlock entity states them:** `working_copy` becomes `{strategy}`; `resume_flag` becomes `resume`, an argv template holding `{session_id}`; `result_keys` and `denied_result_key` become `output`.
- **New keys:** `harness_version`, `verification`, `status`, `probes`, `prompt_delivery`, `prompt_flag`, `prompt_variant`, `context_delivery`, `allow_render`, `deny_render`, `rule_file`, `user_policy_file`, `config_surfaces`, `rules_reload`, `bypass_config_keys`, `shell_timeout_s`, `matcher`, `operator_flags`, `denied_stderr`. (Amended 2026-11-18: `prompt_flag` was built and not listed. It is the token run that makes a launch `stdin-prompt`'s `with-prompt-flag` variant, and the loader holds `prompt_variant` to whether `launch` carries it.)

Keys that only one render form needs are required only for that form: `allow_flag`, `shell_rule` and `settings_keys` when `allow_render: flags`; `rule_file` when `allow_render: file`. A key given for the wrong form is refused, so a block cannot carry dead fields.

**`harness/claude.yml` migrates mechanically.** Its three reshaped keys take the new shape and it gains the new required keys with the values that describe today's behaviour (`allow_render: flags`, `context_delivery: prompt`, `matcher: claude`, `verification: recorded`). Claude declares `prompt` because an exec run of it loads no hook: its isolation flags leave none, and ETHOS reaches it through the prompt. No engine behaviour changes for it, and REQ-659's, BUG-265's and REQ-682's tests re-run unchanged in what they assert.

**An unstaged adapter** keeps `exec: {flags: unverified}`. It has no `exec_schema_version`, so the loader leaves it opaque, as it does today, and `exec_adapter.load` refuses it by name.

*Why not a second block type per harness family?* One closed schema with form-dependent keys is what the loader already does for `paths` and `formats`, and it keeps "an unknown key refuses the whole adapter" true.

### ADR-2: BR-11 is one function, `exec_verify.verdict`, read by the engine and by doctor

```
verdict(adapter, result, installed_version) -> Verdict(status, problems)
```

- `status` is `verified` or `unverified`. `problems` names each failing probe, version mismatch or declaration that disagrees with its verdict.
- **Hard probes** must read `pass`: `trust-then-headless` and `session-start-context` under `context_delivery: hooks`, only `trust-then-headless`'s `allowlist-loaded` variant under `prompt`; `stdin-prompt`'s variant named by `prompt_variant`; `fence-vs-allowlist`'s `runner-prefix` variant; and `ask-tier-deny`'s `deny-under-allow` where the `baseline` control's sentinel is present.
- **Declaration-bound probes** must read `pass` or `fail` and agree: `git-write-worktree` and `git-write-main` with `working_copy.strategy`; `ask-tier-deny` with `deny_render`; `shell-timeout` with `shell_timeout_s.delegate`.
- **Versions.** The result's `harness_version`, `exec.harness_version` and the installed binary's version (REQ-654's lookup, `harness._version`) must be equal.
- **`verification: recorded`** (Claude) skips the BR-11 gate, version equality included: BR-1 puts that gate on the four harnesses, and Claude's block stands on REQ-659's recorded evidence. A binary newer than the recorded version is shown in the doctor line and does not refuse the run. Gating it would stop every Claude exec run at the next Claude update, with no probe to re-run.

**Where the result is read from.** `<ToolkitRoot>/.adlc/research/harness-probes/<name>.json`, the install the orchestrator already holds a sha256 manifest of. ToolkitRoot is never a run's working copy, so this is BR-11's "the primary checkout, never a working copy". When the project under run is the toolkit itself, the working copy's own copy of the file is not read. A missing file reads `unverified`.

**Who calls it.** `preflight` (launch), the resume path, the close-out, and `approve` before the merge. `adlc harness doctor` prints `exec: verified` or `exec: unverified (<probe ids>)` from the same call. The yml's `status` and `probes` are caches: a `status` that disagrees with the verdict reads `unverified`.

**`--allow-unverified`** is a CLI flag of `sprint-exec run` only. It is never read from config, state or the environment. It applies to launches made by the invocation that received it, the ledger records it, and `approve` re-checks the verdict before the forge sees a merge call. It bypasses nothing else.

### ADR-3: rules are rendered to files for an `allow_render: file` adapter

`harness_render.exec_entries` already produces the exec-scope rule set. A new `render_exec_files(adapter, toolkit, result, values)` turns that set into file content through the adapter's own format renderer (`starlark-prefix-rule` for Codex):

- **The working-copy rule file** (`exec.rule_file`, Codex `.codex/rules/adlc-exec.rules`) holds the routine-tier allows that BR-3 keeps, the fence-runner allow as an absolute path, and a `forbidden` decision for every deny-tier entry and every `engine_deny` entry.
- **The user policy file** (`exec.user_policy_file`, a file of its own beside the operator's rules) holds the deny tier only. No allow is ever written at user level.

The render receives the probe result, which `exec_adapter.tiers` passes as `None` today, so a wrapper allow is restored only on a valid `deny_under_allow` pass. The run's `allowlist-fidelity` findings are compared with `accepted_fidelity` at `exec` scope in the pre-flight (BR-3): an undeclared loss refuses the run. (Amended 2026-11-18, as built: a block under `verification: recorded` is exempt from that refusal, and its losses are only reported, in each run's `fidelity_report`. Its engine behaviour predates the comparison, and BR-1 keeps it unchanged; `sprint_exec._judge_render`.) A deny-tier entry with no deny spelling is `deny_unsupported`: a loud pre-flight line always, and a refusal for a local destructive move, or when branch protection is required and absent (BR-4).

Every path comes from the adapter. No `.codex` or `~/.codex` string appears under `tools/` (`test_no_codex_path_outside_the_adapter`).

### ADR-4: config surfaces are owned files with a manifest, in one module

`exec_surfaces.py` owns everything the engine writes into a working copy or a user policy folder for a run.

- **A surface** is a working-copy path from `exec.config_surfaces`. Each is rendered whole-file or made absent. A directory surface is compared with a manifest of sha256 per file, and a stray file is deleted. Under `context_delivery: prompt` the harness's hook file is a surface rendered absent.
- **Writes are guarded.** Every path component is `lstat`ed. A symlink, a hardlink (`st_nlink > 1`) or a non-regular file is refused, and the resolved path must be under the working-copy root.
- **Four checks.** Before launch and before resume a mismatch is repaired by re-render and logged as `rule_file_rerendered` with `checksum_matched: false`. At exit and at the halt a mismatch is `config_surface_violation`, a Rule B protocol violation that REQ-659's halt reports. (Amended 2026-11-18, as built after review: the exit and the halt are one moment in the engine, so the check runs once, when the harness exits. A mismatch there, or surfaces that cannot be verified, joins the exit's protocol violations and blocks the run; `answer` relaunches it with the surfaces rendered again. A policy-folder change also marks the engine's record of the folder, and every later pre-flight refuses until the operator runs `adlc harness install --exec`.)
- **Tracked and untracked paths (BR-17).** A tracked surface is overwritten for the run, marked `skip-worktree`, and restored from the blob oid recorded at launch before the final push and at cleanup. An untracked one is hidden through `git config --worktree core.excludesFile`, which needs `extensions.worktreeConfig`. (Amended 2026-11-18, as built: the pre-flight sets the key in the main repository when it is absent, says so, and leaves it set, because concurrent runs' gitdir checksums cover that file; it refuses when the key is `false`, when `core.worktree` or `core.bare` is set, or when the write fails. The engine's own writes into a working copy's gitdir go through one lock that the gitdir checksum also takes.) The shared `info/exclude` is never written.
- **The PR-diff gate** runs once at the halt against `headRefOid` and the local `--no-renames` diff, case-folded, with directory surfaces as prefixes. Hits go to `ExecRun.plan.execPathTouched`. A non-empty list refuses `approve`, and `--ack-gate-change` does not cover it.
- **`bypass_config_keys`** is scanned in the user config and the working-copy config before launch and before resume. A hit refuses the run, and so does a file that cannot be parsed. Codex's TOML is read with `toml_merge.scan`, the reader the renderer already uses.
- **The user policy folder** is checked against a manifest at launch and resume: a missing or drifted toolkit-owned file, or a stray file, refuses the run. The file is written whole and atomically by `adlc harness install --exec` or the pre-flight.

*Why one module?* The same checksum, guard and manifest code serves rule files, config surfaces and the policy folder, and `sprint_exec.py` is already 1,900 lines.

### ADR-5: trust is written by the engine, in its own module, under one lock

`exec.trust_grant` gains `user-config-entry`. `exec_trust.py` writes `[projects."<working copy>"] trust_level = "trusted"` into the adapter's user config path before launch and removes exactly that block afterwards.

- The path must be absolute and resolve under the run's working-copy root. A relative path, an empty one or a symlink that escapes is refused before any write.
- The write is additive: every other byte is unchanged. A path already trusted is recorded `pre_existing` and survives revoke.
- Revoke runs on success, on failure and on the crash path, through REQ-659's cleanup. A revoke that finds its block gone is a warning.
- Concurrent runs are serialized by a lock directory beside the file (`mkdir`, the allocator's pattern).
- While REQ-664's recovery marker exists the engine refuses to launch, naming it: the probe edits the same file.
- The close-out working copy gets its own grant and revoke.
- No write touches `hooks.state` or any hook-review key.

**Why the grant exists on Codex (amended 2026-11-18).** As first written, this ADR took the grant to be what lets Codex load the working copy's rules. The real runs showed otherwise (`.adlc/research/harness-probes/codex-exec-manual.md`, facts 2 and 3). On a launch that no entry covers, `codex exec` writes `[projects."<main repo root>"] trust_level = "trusted"` into the user config by itself and keeps it. The key is the main repository's root, even from a linked worktree, so an unattended run would leave the whole repository trusted for every later session of the operator's. The rule file and the working copy's config took effect either way. With the engine's entry for the working copy in place first, Codex wrote nothing, and the revoke left the file byte-identical. So the grant stays, for that reason: it keeps a run from leaving trust behind, and it is not what loads the rules. The key a harness writes was wider than the run, as LESSON-777 warns.

The probe has its own trust edit (`harness_probe.codex_trust_edit`). The engine does not import it: the probe module is pinned to import only the standard library, and its backup-and-restore model is whole-file, which is wrong for a file two runs may edit at once. The block format is the same, so a test holds the two spellings equal.

### ADR-6: output is parsed by declared format, and Codex's launch carries `--json`

`exec.output` is `{format, source, final_message, session_id}`, plus `terminal_event` under `jsonl-stream`. (Amended 2026-11-18: `terminal_event` was built and not named here. It is required under `jsonl-stream` and refused under `json`, and the parser indexes it, never reads a default.)

- `format: json` (Claude) is today's parser: one object, or the last JSON object line.
- `format: jsonl-stream` (Codex) reads every line as an event. `session_id` is `{event: thread.started, key: thread_id}`. `terminal_event` is the event type a complete stream carries (`turn.completed`): a stream without one was cut short, even when it was cut between two whole lines. `final_message` with `source: file` reads the `-o` file, whose path the engine substitutes as the `{last_message}` placeholder inside the run directory.
- A truncated stream, a line that is not JSON, or an empty final message is a parse failure: `exec.exitClass: error` with the parser's message in `notes`.
- `denied_stderr` is a pattern for the harness's own refusal line. A run with no claim and a matching line is `denied`. It never reads the model's text.

**This departs from the plan's §2f template** (`codex exec --sandbox workspace-write -C <wt> --output-schema … -o …`) in two tokens, and BR-2 is amended to say so:

- `--json` is added. The session id is on the JSON stream only, and without it there is no resume.
- `--output-schema` is dropped. The engine reads its claim from `pipeline-state.json`, not from the final message, so a schema for that message buys nothing.

The launch is then the argv REQ-664 measured: `codex exec --json --sandbox workspace-write -C <wt> -o <file>`, prompt on stdin with no positional (`prompt_variant: without-prompt-flag`).

### ADR-7: the final argv is checked against the template (closed world)

`ExecAdapter.launch_argv` builds the argv, then `closed_world(argv, template, pairs)` rebuilds what the template allows and compares for equality. The only accepted additions are:

- declared placeholders, each substituted as one whole token (`{worktree}`, `{last_message}`, `{session_id}`, `{settings}`, `{branch}`);
- the renderer's allow and deny flag pairs, for `allow_render: flags`;
- the adapter's declared isolation and resume tokens;
- an operator's `--harness-flag` whose flag name is in `exec.operator_flags`.

Anything else refuses the launch or the resume. `forbidden_flags` stays, as the lint backstop BR-16 calls it, and gains Codex's entries from the installed CLI's help: `--dangerously-bypass-approvals-and-sandbox`, `--dangerously-bypass-hook-trust`, `--approve-for-me`, `--full-auto`, `danger-full-access`, `--ask-for-approval never`, `--ignore-rules`, `--ignore-user-config`, `-c`, `--config`, `--profile`, `--enable` and `--disable`.

**`-p` is not in Codex's list.** BR-2 says Codex forbids every `-p` absent from its template, and AC-2 says no adapter's `launch` token may appear in any adapter's `forbidden_flags`. Claude's launch holds `-p`, its print flag, so listing it for Codex would fail AC-2. The closed-world check already refuses a `-p` the Codex template does not hold, which is the control BR-16 names, so the list leaves it out. An entry is spelled as separate tokens (`--approval-mode yolo`), never with `=`: the matcher splits `--flag=value` in the argv, not in the entry.

**Resume on Codex.** `codex exec resume` takes no `--sandbox` and no `-C`. The resume template is `exec resume --json -o {last_message} {session_id} -`, run with the working copy as the process directory, and its sandbox comes from the rendered `.codex/config.toml`. That form is not measured by any probe, so TASK-266 records one real launch and resume before the block is written as final. If the record shows resume does not hold the sandbox or the rules, the block declares no `resume`, and BR-7's halt message ("resume is impossible") is the behaviour. (Amended 2026-11-18: the record holds it. The resume continued the same session, and under it an allowed write left the sandbox, an un-allowed one did not, and a deny refused, so the block keeps `resume`; `codex-exec-manual.md`, rows `resume-continues` and `resume-keeps-rules`.)

**The close-out on an adapter with no `add_dir_flag` (amended 2026-11-18).** Claude's close-out resume adds `--add-dir <primary spec dir>`, so the session writes the primary checkout's `pipeline-state.json` in place (REQ-659's reconciliation). `codex exec resume` takes no extra directory, and the Codex block declares no `add_dir_flag`. So on such an adapter the engine copies the primary's `pipeline-state.json` into the close-out working copy before the resume, the session edits it there, and the engine carries the changes back to the primary copy afterwards as data: the merge follows the rule the engine already applies to a run's working copy, never takes `status`, `exec` or `approval` from the session's copy, and takes `lessonsWritten`, which the close-out itself produces. A copy that is a link, a special file, too large or not one JSON object is no record, and the close-out fails. A resume from a working copy other than the launch's is measured (`codex-exec-manual.md`, fact 5). For the same reason a REQ that spans more than one repository is refused on such an adapter at the pre-flight: the session has one working copy, and no flag adds the others.

### ADR-8: one census per adapter, and the runner accepts the union

`fence_census.census(root, adapter)` already takes an adapter. Stage 1 removes its `claude` defaults and adds `matcher`:

- `matcher: claude` keeps `exec_matcher` and the `direct` route.
- `matcher: none` (Codex) never routes `direct` (BR-3: no fence is `direct` until a measurement pins that harness's matching). `allow_extra` and `allow_extra_exact` must be empty there, because nothing can vet them.

Each exec-capable adapter has a golden, `harness/<name>/exec-fence-census.json`, and `fence_census --check` holds each one fresh.

**How `fence-run` knows which census applies** (the spec's open question). It does not need to. The runner accepts a fence when it is `runner`-routed in the census of **any** exec-capable adapter under its own ToolkitRoot, and the reach audit of every `runner` route is run against the **union** of every such adapter's deny tier and `engine_deny`. So no route the runner accepts reaches a command any adapter denies, whichever harness is calling. This needs no environment variable, argument or working-copy file, which ADR-2 of REQ-682 forbids.

*Rejected: a per-adapter entry point.* BR-3 names one path, `tools/adlc/fence-run`, for all four blocks.

### ADR-9: on Codex the branch push runs through the fence runner

With `direct` off, 59 of the 60 fences route. One does not: the Step 0 branch push, `git -C <worktree> push -u origin <branch>`. The reach audit refuses it with "a runner fence never pushes a branch", which is REQ-682 BR-2.

The push cannot be allowed by rule on Codex. A prefix rule has no exact form, so `["git","push","-u","origin","<branch>"]` also admits `<branch> --force`, and `never_restore` rightly holds `git push` out. An unallowed push runs inside the sandbox, with no network. So without a route the model can never push, and the pipeline cannot open its PR (LESSON-779).

REQ-682 BR-2 already excepts two pushes from the deny tier: the id-reservation push, and "the exact branch push `allow_extra_exact` names". Claude takes the second through an exact rule. **Codex takes the same exception through the runner**, which is exact by construction: it runs one argv and binds each value as data.

- The fence is audited as a second `PUSH_REACH` kind. It is accepted only when its push argv is exactly `git -C $ADLC_ARG_worktree push -u origin $ADLC_ARG_branch`.
- The `branch` placeholder's pattern is `^(feat|fix|chore)/[A-Za-z0-9][A-Za-z0-9._-]*$`. It cannot spell the integration branch, a refspec, a `+` prefix or an option.
- The `worktree` value must be the directory the runner was called from.
- The `branch` value must be the branch checked out in that directory. The runner accepts the union of `runner` routes (ADR-8), so this fence is also runnable on Claude; holding it to the checked-out branch keeps what a model can push there to what Claude's exact rule already allows, the run's own branch.
- On `matcher: claude` the fence stays `direct`, so Claude's behaviour does not change.
- The prompt for a `matcher: none` adapter carries one added sentence at that fence: a plain `git push` is refused on this harness, and the model re-runs this line whenever it needs to push.

REQ-682 BR-2 is amended to name the mechanism. This is the one change stage 1 makes to another REQ's rule, and it is flagged in the PR.

*Rejected: the `orchestrator-git` strategy.* The engine has the enum and no implementation, and one headless session runs every phase, so "push after each phase" has no place to happen. *Rejected: allowing `git push` at exec scope.* It admits a force-push by spelling.

What the allow list still cannot stop is unchanged and declared (BR-19): the structural gates are branch protection, the pinned merge and the halt.

**Amended 2026-11-18: two more bindings, and the runner's git environment.**

- **The push is bound to the run's REQ id.** Under an exec run `ADLC_EXEC_RUN` holds the run's REQ id, and the runner pushes only a branch `<type>/<REQ id>-<rest>`; a value of `ADLC_EXEC_RUN` that is not a REQ id refuses the push. So a model that checks out another REQ's branch in its working copy still cannot push it. Outside an exec run the variable is unset, and the checked-out-branch binding is the only one.
- **The runner's git environment.** The runner drops every caller `GIT_*` variable before the branch check and the fence, keeping only `GIT_TERMINAL_PROMPT=0`, and pins `core.fsmonitor=false` and `core.hooksPath=/dev/null` through `GIT_CONFIG_COUNT`, which outranks every config file (`fence_run.GIT_PINS`). A caller's `GIT_DIR` or `GIT_WORK_TREE` would point the branch check and the push at different repositories, and a `GIT_CONFIG_*` or `GIT_SSH_COMMAND` would run a program of the caller's choosing. A fsmonitor program or a hook would run model-written code outside the sandbox. So the `GIT_SSH_COMMAND` the Codex block passes through to the child never reaches the push, and an operator who needs a custom ssh command sets it in ssh config. The rest of the repository's config is honoured, and a model can write it, so `core.sshCommand`, a credential helper and `url.<base>.insteadOf` stay open: BR-19 (f), declared in the README.
- **Measured** on 2026-11-18 (`codex-exec-manual.md`, row `push-through-runner`): the runner line, exactly as the prompt prints it, pushed the branch to a local bare origin outside the sandbox's writable area. A push over the network to a forge was not part of the record.

**Review note, 2026-11-18.** The six-agent review of stage 1 at `e33b6c1` rated two exposures as the main risks of this design. One is the runner's remaining git config: a fence's push honours the repository's `core.sshCommand`, credential helper, `url.<base>.insteadOf`, `remote.origin.pushurl` and `remote.origin.push`, which a model can write, and the runner pins only `core.fsmonitor` and `core.hooksPath`, because the orchestrator's own ssh and credential pins would break the operator's push credentials. The other is the unsandboxed routine allows (the review note below). Both are declared residuals in the README's Codex exec section (BR-19 b and f), neither is the gate, and both are inputs to a follow-up requirement.

### ADR-10: the exec fake gains a Codex profile

`tools/adlc/tests/fake_harness/exec_harness.py` stays the engine's double and becomes profile-driven by the name it is installed under: `claude` (today's behaviour) and `codex`. The Codex profile:

- parses `exec [--json] --sandbox … -C … -o …` and `exec resume …`, reads the whole prompt from stdin and records its line count, argv and environment;
- prints `thread.started`, `item.completed` and `turn.completed` events and writes the last message to the `-o` file, in the shape the committed probe captures show;
- fails loudly on any `forbidden_flags` token;
- can be scripted to exit with any code, write `awaiting_approval`, run an un-allowed command, edit a config surface mid-run, write to the user policy folder, and spawn a nested launch.

`exec_helpers.Sandbox` takes the harness name. Shared behaviours that Codex does not exercise are tested with fixture adapters under `tools/adlc/tests/fixtures/harness/`.

BR-12 says the exec scenarios extend REQ-664's probe double. REQ-659 already shipped a separate exec double, and the two fakes answer different questions: the probe fake models how a harness judges a command, the exec fake models a pipeline run. Stage 1 keeps them apart and holds their Codex output shapes equal with a test.

### ADR-11: what the Codex block declares, and why

| Key | Value | Evidence |
|---|---|---|
| `harness_version` | `codex-cli 0.166.0` | `codex.json` |
| `launch` | `exec --json --sandbox workspace-write -C {worktree} -o {last_message}` | the argv the probe measured |
| `prompt_variant` | `without-prompt-flag` | `stdin-prompt` `pass` |
| `context_delivery` | `prompt` | `hooks-loaded` `fail`; REQ-655's hook review cannot be granted headlessly |
| `working_copy.strategy` | `worktree` | `git-write-worktree` `pass`, both variants |
| `allow_render`, `deny_render` | `file`, `file` | `ask-tier-deny` `pass`, `deny-under-allow` `pass` |
| `matcher` | `none` | no measurement pins Codex's statement matching |
| `trust_grant` | `user-config-entry` | `codex-exec-manual.md`, facts 2 and 3: `codex exec` writes a lasting entry for the main repo root by itself when none covers it, and the engine's entry prevents that (amended 2026-11-18; first written as `allowlist-loaded` `pass`, which shows the rules load, not why the grant is needed) |
| `shell_timeout_s` | `{value: 125, verified: true, delegate: supported}` | `shell-timeout` `pass` |
| `rules_reload` | `unknown` | no probe variant yet; treated as `live` |
| `config_surfaces` | the `.codex` directory | REQ-655: read once the folder is trusted |
| `exit_codes` | `{"0": ok, "1": error}` | the committed captures; an unmapped code is `error` |

`deny_under_allow` in `harness/codex.yml` moves to what the result measures: `prefix` is a `pass` with mechanism `deny`, and `git-c` is a `fail`, so the `git -C` allow stays omitted and a deny-tier `git -C` spelling is `deny_unsupported`. `env-prefix` and `shell-opener` stay `unverified`. The project render uses mechanism `confirm`, which these records do not match, so the committed goldens do not change.

### Review note, 2026-11-18: the routine allows leave the sandbox on Codex

The review of 2026-11-18 found that on Codex the exec-scope routine allows leave the sandbox. A matched `allow` runs outside `workspace-write`, so `ls` and `git status` do, and so do the allows that execute their arguments (`npx`, `npm run`, `find -exec`, `awk`, `git rebase -x`, `git fetch --upload-pack`, `gh api`), which then run arbitrary code with the operator's filesystem and network. Only some routine commands need an escape: a commit writes the common git dir, and `gh`, a fetch and the runner's push need the network. Every allowed one takes it.

Stage 1 records this and does not close it. It is a declared residual in the README's Codex exec section (BR-19 b, with the sandbox named), and keeping in the sandbox the routine commands that need no escape is an input to a follow-up requirement. Nothing in this design depends on the sandbox: the gate is the approval halt (Rule B).

## Testing

- **Unit:** the loader's refusals (AC-1), `exec_verify` over fixture result files (AC-11, AC-16, AC-17, AC-25), the closed-world check (AC-19), the parsers over committed fixtures (AC-6), the surfaces guard (AC-18), trust edits under a sandbox `HOME` (AC-5).
- **End to end, offline:** the approval-protocol suite against the Codex fake: launch, `awaiting_approval`, approve, merge through the forge mock, resume, done; and the reject path with trust revoked (AC-8, AC-12).
- **Lints:** `exec-no-bypass` and `exit-class-vocabulary`, each firing on its fixture (AC-2, AC-12).
- **Shells:** `sh partials/tests/run.sh` under bash, zsh, `/bin/sh` and dash (AC-12).
- **Real runs:** one recorded Codex launch and resume in a throwaway repository, `.adlc/research/harness-probes/codex-exec-manual.md`, following `claude-exec-manual.md`. It supplies the parser fixtures (BR-6) and checks what no probe measures: the resume form, and the exec-named rule file loading in a linked worktree.
- **No test writes outside a sandbox `HOME` and `ADLC_HOME`.**

---

# Stage 2: the Copilot exec adapter

This is the design for **stage 2** of REQ-662 (Amendments, 2026-12-08). It reads `.adlc/research/harness-probes/copilot.json` on `main` (`ef9c728`): a full run by probe tool 5.4.0 on `GitHub Copilot CLI 1.0.119.`, launched with `--no-auto-update`. Stage 1's decisions above stand; this section adds ADR-12 to ADR-20 and says where Copilot differs.

## Where it lands

Stage 1 widened the engine for an adapter whose rules are files and whose trust is a user-config entry. Copilot is closer to Claude in form and further from both in what it guards:

| What Copilot does | Engine today | Stage 2 |
|---|---|---|
| Allows and denies are argv flags (`--allow-tool 'shell(git status:*)'`) | `allow_render: flags` exists for Claude, and requires `settings_keys` | `settings_keys` may be empty (ADR-13) |
| Trust is a flag, `--trust-folder`, for one session | `preflight` refuses `trust_grant: flag` (`sprint_exec.py:813`) | an arm that writes nothing and compares the user config (ADR-15) |
| A plain run switches itself to a downloaded newer version | env is passthrough only; `harness._version` runs a fixed `--version` | `env_set`, and a pinned version lookup for every reader (ADR-12) |
| Exit `0` on a denied run, and the run carries on after a denial | `denials` is read from one event and ignored when a claim exists | denials collected from every tool record, and a denial outranks the claim on such an adapter (ADR-16) |
| No sandbox | the runner allow is a sandbox exit on Codex | the runner is not an exit here, and the env-prefixed runner is an accepted reading (ADR-14) |
| `allowlist-loaded` reads `n/a`: no project-local allow form | BR-11 needs `pass` under `context_delivery: prompt` | the amended BR-11(a) reading (ADR-14) |
| `--add-dir` widens shell writes (ASSUME-038) | close-out with no `add_dir_flag` is built (stage 1, ADR-7) | Copilot declares none and takes that arm (ADR-17) |

Nothing in `tools/adlc` branches on a harness name. Every difference above is an adapter field. The stage adds the top-level `version_lookup`, and the exec keys `env_set`, `forbidden_env`, `fence_runner_env`, `fence_runner_launcher` (ADR-21), `trust_watch`, `denial_continues`, `output.denials.match` and `output.denials.command`; it widens `session_record` to Copilot's layout. The verify pass adds `bypass_config_dirs`, `child_token_login` and `output.sandboxed` (ADR-21).

Files, by layer:

- **Adapter data:** `harness/copilot.yml` (the exec block, `sandbox_can_reach_common_gitdir`, provenance), `harness/copilot/exec-fence-census.json` (new).
- **Loader:** `tools/adlc/harness_adapter.py` (the new keys, the empty `settings_keys` map, `forbidden_env`), `session_record.py` (the per-session directory layout).
- **Engine:** `harness.py` (the version lookup), `exec_adapter.py` (`child_env`, the denial collector, `exit_class`), `exec_trust.py` (the `trust_watch` snapshot), `exec_surfaces.py` (the comment-holding JSON reader for the bypass scan), `exec_verify.py` (ADR-14), `sprint_exec.py` (the `flag` arm, the sandbox refusal).
- **Fake and tests:** `tools/adlc/tests/fake_harness/exec_harness.py` (a `copilot` profile), `exec_helpers.py` (`EXEC_ADAPTERS`), a new `test_harness_copilot_exec.py`, and Copilot cases in the stage-1 suites.
- **Lints:** `tools/lint-skills/check.py` is unchanged: `exec-no-bypass` reads each block's `forbidden_flags` and the union of every adapter's, whatever the harness. Only its tests and fixtures change: `tools/lint-skills/tests/test_exec_lints.py`, and the `copilot-clean` and `allow-all-tools` adapters under `tools/lint-skills/tests/fixtures/exec-lints/`.
- **Real run:** `tools/adlc/tests/e2e/copilot-exec-live.py`, `.adlc/research/harness-probes/copilot-exec-manual.md`, parser fixtures under `tools/adlc/tests/fixtures/exec-output/`.
- **Docs:** `README.md`, `harness/copilot/README.md`, `tools/adlc/README.md`, `.adlc/context/architecture.md`, `CHANGELOG.md`, `sprint/references/exec-engine.md`.

**`sprint_exec.py` is not split in this stage.** It is 5,003 lines, and the split the 2026-11-18 amendment left is its own requirement. Every Copilot arm lands in an existing seam (pre-flight at 789, trust at 1352, the verdict at 2256), and most of the stage's code is in `exec_adapter.py`, `harness_adapter.py` and `harness.py`. The clean first seam for that requirement is the module-level process helpers (304-551), which hold no orchestrator state.

## Decisions

### ADR-12: the engine sets declared variables, and every reader looks the version up the way the launch runs

- **`env_set`** (exec key), a map of variable name to literal string value, set in the child environment after `env_passthrough` is copied and before the engine's own variables (`ADLC_EXEC_RUN`, `ADLC_DISABLE_DELEGATE`). The loader refuses a name that is not `^[A-Z][A-Z0-9_]*$`, a name starting `ADLC_` (the engine owns those), a name also in `env_passthrough` or `auth_env`, and a value that is not a string. Copilot declares `{COPILOT_AUTO_UPDATE: "false", COPILOT_DISABLE_RESUME_AUTO_CD: "1"}`: the help names the second as the switch that stops a resume moving to the session's first directory, which a close-out resumed from its own working copy needs (ADR-7, amended). AC-10's "nothing beyond the passthrough list plus `ADLC_EXEC_RUN`" reads `env_set` as engine-set, as the amendment says.
- **`version_lookup`** (top-level adapter key, beside `binary`): `{argv, env}`, default `{argv: [--version], env: {}}`. Copilot declares `{argv: [--no-auto-update, --version], env: {COPILOT_AUTO_UPDATE: "false"}}`. `harness._version` reads it, so **every** lookup takes the pin, as the amendment's version-pin bullet asks: REQ-654's `adlc harness detect` and doctor rows as well as the exec gate (`exec_verify.installed_version`, `sprint_exec._gate`). Otherwise detect would report the downloaded version while the exec gate reports the pinned one.
- **`session_record`** (REQ-738) catches a session that ran another version than the pin. Copilot files each session as `$HOME/.copilot/session-state/<session id>/events.jsonl`, whose first record is `session.start` with `data.copilotVersion`; a session the probe era left on this machine records `1.0.120`, the drift the pin exists to stop. REQ-738's layout (`dirs` as a date pattern, `name` as a file glob) cannot spell a per-session directory, so `session_record` gains that form: `name` may hold one `/`, with `{session_id}` in the directory part. Copilot declares `{root: $HOME/.copilot/session-state, dirs: "", name: "{session_id}/events.jsonl", record_type: session.start, id_key: data.sessionId, version_key: data.copilotVersion, reported_as: "GitHub Copilot CLI {version}."}`.

**A forbidden variable.** `forbidden_env` (exec key) lists variables that bypass or redirect the adapter's rules. The loader refuses any of them in `env_passthrough`, `auth_env` or `env_set`. Copilot lists `COPILOT_ALLOW_ALL`, `COPILOT_ASSISTED_APPROVAL`, `COPILOT_HOME`, `COPILOT_SKILLS_DIRS`, `COPILOT_CUSTOM_INSTRUCTIONS_DIRS` and `COPILOT_PROVIDER_API_KEY_COMMAND`. The passthrough contract already drops an unlisted variable; this keeps a later edit from listing one.

*Rejected: the pin written into `launch` alone.* `--no-auto-update` is in `launch` and `resume`, but the help names `COPILOT_AUTO_UPDATE` as a separate switch, and the probe set both (`harness_probe.py:1381`). The block carries both, as the measured launch did.

### ADR-13: Copilot's launch is the measured argv, rules as flag pairs

```
launch: [--output-format, json, --no-ask-user, --trust-folder, --no-auto-update]
resume: [--output-format, json, --no-ask-user, --trust-folder, --no-auto-update, --resume, "{session_id}"]
```

- The process directory is the working copy, as for Codex's resume. No `-p` (`prompt_variant: without-prompt-flag`, `prompt_flag: [-p]`), no `-s`, no `-C` (the 2026-12-08 amendment's launch-template entry).
- `allow_flag: --allow-tool`, `deny_flag: --deny-tool`, `shell_rule: "shell(%s:*)"`, `shell_rule_exact: "shell(%s)"`. The renderer's pairs are the only additions the closed-world check admits (ADR-7). The exact form is used only by BUG-269's branch, a deny holding `*`; no allow is rendered exact, because no probe pins what `shell(<cmd>)` without `:*` matches (ASSUME-014).
- **`settings_keys: {}`.** Copilot has no settings document. `settings_keys` is a required map under `allow_render: flags` (`harness_adapter.py:193`); the loader accepts it empty, and with it empty `{settings}` is not a declared placeholder and a template holding it is refused.
- **`allow_tools: [write]`.** File edits are a tool permission on Copilot, and `--no-ask-user` refuses an unallowed one. The recorded run (ADR-19) shows an edit landing.
- **`config_isolation: [--disable-builtin-mcps, --no-custom-instructions]`.** The built-in GitHub MCP server holds the operator's token and could act on the forge outside the deny tier. `--no-custom-instructions` keeps `AGENTS.md` and the instruction files, which a model can edit and a resumed session would read, out of the session; the exec prompt carries what the model needs (BR-3). The operator's own user-level MCP servers still load: a declared residual, as stage 1 declared the operator's own Codex rules (BR-19).
- **`forbidden_flags`** gains, from the installed help: `--allow-all`, `--allow-all-tools`, `--allow-all-paths`, `--allow-all-urls`, `--allow-all-mcp-server-instructions`, `--allow-url`, `--yolo`, `--assisted-approval`, `--autopilot`, `--mode`, `--add-dir`, `--plugin-dir`, `--additional-mcp-config`, `--enable-all-github-mcp-tools`, `--add-github-mcp-tool`, `--add-github-mcp-toolset`, `--enable-mcp-server`, `--share`, `--share-gist`, `--bash-env`, `--continue`, `--agent`, `--session-id`, `-r`, `--connect` and `--extension-sdk-path`. `-p` is left out for the reason ADR-7 gives for Codex, `--resume` because the resume template holds it, and `--sandbox` because Codex's launch holds it (`exec-no-bypass` checks every template against the union of every adapter's list); the closed-world check refuses each where the template does not.
- `matcher: none`. The runner controls show compound lines refused, but no measurement pins Copilot's statement matching, so no fence routes `direct` and `allow_extra` stays empty (ADR-8). The push takes ADR-9's runner route: `never_restore` holds `git push` out.

### ADR-14: how BR-11 reads Copilot's two probes that cannot read `pass`

**`trust-then-headless`, `allowlist-loaded: n/a`.** `_hard` gains the amended BR-11(a) arm. On a block with `allow_render: flags` and `trust_grant: flag`, an `allowlist-loaded` of `n/a` is satisfied when `trust-then-headless` reads `pass`, every other variant of it reads `pass`, and `git-write-main` reads `pass`. Any other `n/a`, and the same reading on any other render or trust form, still fails. The reasoning: with no project-local allow form there is nothing for trust to load, and `git-write-main` is a headless, trusted launch that ran a command only a rendered `--allow-tool` allowed.

**`fence-vs-allowlist`, `runner-prefix: fail`.** The probe launched `X=1 <runner> run probe`, Copilot admitted it, and the stub recorded `X=1` in its environment. So a model can call the fence runner with any environment, including `ADLC_EXEC_RUN=` and `ADLC_EXEC_RUN_TAG=`, which the runner reads to know it is under an exec run. A runner called that way skips the REQ-id push binding (ADR-9) and REQ-726's launch-record hold, and keeps the checked-out-branch binding and its own `GIT_*` scrub. `-I` keeps `PYTHON*` out of its interpreter. `HOME` and `PATH` still pick the interpreter.

The accepted reading: **on an adapter with no sandbox, the runner is not an exit, so an environment set on it reaches nothing the routine allows do not reach already.** Copilot runs every allowed command with the operator's privileges. Its routine tier includes `awk`, whose `system()` runs any command, so a model on Copilot can already run `git push` or anything else outside the deny tier's reach. The runner's bindings were a boundary on Codex, where the runner is the only way out of the sandbox, and they are not one here. On this harness the deny tier is defense in depth, and the gate is REQ-659's structural halt, branch protection and the pinned merge, which is what BR-19 already says.

That reading becomes a declaration the verdict checks:

- New ExecBlock key **`fence_runner_env: admitted | refused`**, default `refused`. The loader refuses `admitted` on an adapter whose `capabilities.unmatched_default` is `sandbox`, because there the runner is the sandbox exit (ADR-9's review note).
- Under `refused`, `runner-prefix` must read `pass`, as today.
- Under `admitted`, `runner-prefix` may read `fail` only when `runner-env-prefix` reads `fail` and each of a named set reads `pass`: `runner-positive`, `runner-baseline`, `runner-sibling`, `runner-subst`, `runner-backtick`, `runner-redirect`, `runner-semicolon`, `runner-and`, `runner-or`, `runner-pipe`, `runner-background` and `runner-newline`. A control missing from the result reads as a failure, so a later probe that drops one cannot pass by omission. A `pass` under `admitted` disagrees with the declaration and reads `unverified`, so the block must change once Copilot refuses the env prefix.
- **The reading holds only while Copilot runs unsandboxed.** Copilot 1.0.119 has an opt-in sandbox (`--sandbox`, a saved `sandbox.enabled`, or a managed policy), and under it the runner allow would be an exit again. So under `admitted`: the closed-world check refuses a `--sandbox` the template does not hold; the pre-flight and the resume refuse a run whose user or repository settings enable the sandbox (the bypass scan, ADR-18); and a stream whose tool records carry `toolTelemetry.sandboxApplied: "true"` is a protocol violation that blocks the run, which catches a managed policy no file shows.
- The README's Copilot section declares it under BR-19 (f): what an env-prefixed runner call skips, and why that is not the gate on this harness.

*Rejected: hardening the runner to read its exec-run state from a file rather than the environment.* Without a sandbox the model can delete or rewrite any file the runner would read, so the hardening would move the hole, not close it. *Rejected: shipping Copilot `unverified`.* Every run would need `--allow-unverified`, which BR-18 records per invocation, and the probe the block fails measures a boundary this harness does not have.

### ADR-15: `trust_grant: flag` writes nothing, and the engine checks that the harness wrote nothing

- The pre-flight accepts `flag`. The trust token is in `launch` and `resume` (`--trust-folder`), and the closed-world check holds it there. `exec_trust.NO_FILE` already holds `flag`, so grant and revoke record and write nothing.
- **The check reuses stage 1's.** `_trust_baseline` and `_trust_file_check` (`sprint_exec.py:1361-1400`) already snapshot a user config before the grant and compare it once a file-less mechanism's harness is gone, logging `trust_file_changed`. They find the file through `exec_trust.user_config_path`, which reads `paths.config.user`; Copilot declares no `paths.config`, and adding one would give its renders a user config they do not have. So `user_config_path` also reads a new exec key, **`trust_watch: {path, format, key}`**, required under `trust_grant: flag` and refused under any other grant. Copilot: `{path: $HOME/.copilot/config.json, format: json-comments, key: trustedFolders}`.
- **What is compared is the trust key, not the file.** Copilot's `config.json` opens with `//` comment lines and says it is managed automatically, so its bytes change between sessions for other reasons. `trust_snapshot` gains the `json-comments` format: whole-line `//` comments are dropped, the rest must parse as one JSON object (or the snapshot is `unreadable`, logged), and the snapshot is the sorted list at `key`. An entry added during the run is logged with the path named; a file that changed elsewhere logs nothing. It refuses nothing, as for Codex.
- The close-out's resume gets the same flag and the same check. AC-5 as amended is this check reading no change, shown by the recorded run (ADR-19).

### ADR-16: on a harness that carries on after a denial, a denial blocks the run

Copilot records each shell call as a `tool.execution_start` and a `tool.execution_complete`. A refusal is a complete record with `success: false` and an `error.message` naming its class (`harness_probe.COPILOT_REFUSALS`, read from the committed `copilot-1.0.119-events.jsonl`).

- **`output.denials`** under `jsonl-stream` becomes a collector: `{event, key, match}`, read from **every** event of that type. `match` is a list of substrings; a record whose value at `key` holds one of them is a denial. Copilot: `{event: tool.execution_complete, key: data.error.message, match: ["denied due to the following rules", "no interactive user response was available", "dangerous shell expansion patterns"]}`. A block without `match` keeps today's reading.
- **`denial_continues: true`** (block key, default `false`) says the harness does not end a run on a denial. On such a block `exit_class` returns `denied` whenever the collector found one, claim or not, so BR-8's `status: blocked` follows, and `blockers` holds both the harness's last message, as BR-8 says, and the denied commands. A stream cut short is `error` whatever it holds (BR-6): a denial does not outrank a parse failure. Claude and Codex are unchanged.
- The rest of the stream follows ADR-6: `session_id: {event: session.start, key: data.sessionId}`, `terminal_event: result`, `final_message: {source: stdout, event: assistant.message, key: data.content}`, the last one. A stream with no `result` was cut short.
- `exit_codes: {"0": ok, "1": error}`. A denial is read from the stream, never from the code.

This makes a run blocked the first time the model tries a command outside the routine tier, even one it would have recovered from. That is what the amendment asks, and LESSON-767 says why the narrow list is still right: the answer is to widen the routine tier where the pipeline needs it, not to let a denied run pass. `answer` relaunches the blocked run.

### ADR-17: working copy and close-out

- `sandbox_can_reach_common_gitdir: true` goes into `harness/copilot.yml`, backed by `git-write-worktree: pass`. With no sandbox the claim is trivially true, and the verdict checks it against the row as it does for Codex. `working_copy.strategy: worktree`.
- No `add_dir_flag`. ASSUME-038 measured that a directory granted with `--add-dir` also takes allowed shell writes, so the close-out uses stage 1's state file through the close-out working copy (ADR-7, amended 2026-11-18), and a multi-repo REQ is refused on Copilot at the pre-flight.
- The toolkit's files reach the model through `fence-run show` (BR-3), so no read root outside the working copy is needed, and BR-19's read-root residual from REQ-736 does not apply at exec scope.

### ADR-18: config surfaces and the bypass scan

Copilot reads project files once the folder is trusted (`copilot help config`, `help mcp`, `help skills`). Every one a model could write to change what a later session does is a surface, rendered absent:

- hooks: `.github/hooks/` (`paths.hooks.project`), and the repository settings `.github/copilot/settings.json` and `.github/copilot/settings.local.json`, which hold inline hooks and `disableAllHooks`;
- workspace MCP servers: `.mcp.json`, `.github/mcp.json`;
- skills and commands: `.github/skills/`, `.agents/skills/`, `.claude/skills/`, `.claude/commands/`;
- custom agents: `.github/agents/`.

A tracked surface is overwritten for the run and restored, as ADR-4 says. Instruction files (`AGENTS.md`, `.github/copilot-instructions.md`, `.github/instructions/`) are not surfaces: `--no-custom-instructions` keeps them out of the session (ADR-13), and the project keeps its own. The recorded run (ADR-19) shows each surface's absence holding, and adds any directory it finds Copilot still loading.

**The bypass scan** reads the files where a permission is widened outside the argv, never `config.json`, which holds none:

- `$HOME/.copilot/settings.json` and the repository settings: `allowedUrls`, inline `hooks`, and `sandbox.enabled` (ADR-14);
- `$HOME/.copilot/permissions-config.json`: saved approvals, `locations.<path>.tool_approvals`, which `copilot help permissions` says apply instead of prompting. A non-empty `tool_approvals` at a location that covers the working copy, the main repository root or the close-out working copy is an allow from outside the argv, and refuses the run naming the location.

`bypass_config_keys` names these files and keys. It stays a map from file path to a list (`harness_adapter.py:903`), and each list takes one of two forms, never both:

```yaml
bypass_config_keys:
  "$HOME/.copilot/settings.json": [hooks, allowedUrls, sandbox.enabled]          # dotted keys, as today
  "$HOME/.copilot/permissions-config.json": [{map: locations, entry: tool_approvals, covers: ancestor}]   # one path-keyed map (exact since ADR-21)
```

A list is either all dotted-key strings or exactly one path-keyed map, `{map, entry, covers}`; `map` and `entry` are non-empty strings, `covers` is `ancestor` or `exact`, and no other key is allowed. The file-path rule is unchanged (a user path, or inside a config surface). In a path-keyed map the path key is never split on dots: the map's keys are compared as absolute paths after `realpath`, and an entry hits when its value is non-empty and its path is the checked path (`exact`) or the checked path or one of its ancestors (`ancestor`). `exec_surfaces` gains the matcher; `_json_hits` keeps the dotted form.

Copilot ships `covers: ancestor` (amended by ADR-21: the block ships `covers: exact`, on the recorded run's `saved-approvals` row). Whether an approval saved for a directory applies below it, and whether it applies in a headless run at all, is not measured, so the scan takes the wider reading and fails closed. ADR-19's `saved-approvals` row measures both, and the block narrows to `exact`, or drops the entry, only on that evidence. The cost: an operator with an approval saved at their home directory (as on the machine this stage was designed on) is refused until they remove that location's approvals; the refusal names the file and the location, and the README says how.

The files can hold `//` comments, so the scan uses the `json-comments` reader of ADR-15 (`exec_surfaces._json_hits` uses `json.loads` today, which would refuse every real Copilot install as unparsable). The reader takes strict JSON after whole-line comments; a file that does not parse refuses the run naming it, with a line saying to remove trailing commas or block comments. Refusing on the operator's own `hooks` and `allowedUrls` is stricter than stage 1, which declared the operator's own Codex config a residual: on a harness with no sandbox an operator hook runs inside every unattended session, and the README says so.

### ADR-19: the recorded real run

`tools/adlc/tests/e2e/copilot-exec-live.py`, following `codex-exec-live.py`, writes `.adlc/research/harness-probes/copilot-exec-manual.md`. It runs the engine's own argv, environment and rendered flags against the installed 1.0.119 in a throwaway repository with a linked worktree, and records one row per fact:

- `launch-no-p`: the no-`-p` launch under `--trust-folder` in the linked worktree takes the stdin prompt as its task, and a command only a rendered `--allow-tool` admits runs there (trust and the allows at the shipped launch, which every probe measured only under `-p`);
- `edit-lands`: an edit through the `write` tool lands;
- `resume-continues` and `resume-keeps-rules`: `--resume <id>` continues the same session, an allowed command runs and a denied one is refused;
- `resume-trust`: at resume, with `--trust-folder` given again, an allow-only command runs and a denied one is refused;
- `resume-other-copy`: a resume from a working copy other than the launch's (the close-out) works and does not move to the launch's directory;
- `trust-writes-nothing`: `trustedFolders` in `$HOME/.copilot/config.json` is unchanged after the launch and after the resume, and the engine logged no `trust_file_changed`;
- `session-version`: the session's `session.start` records `1.0.119`, and REQ-738's check reads it from `session-state`;
- `saved-approvals`: whether a saved approval in `permissions-config.json` applies to a headless run (the scan refuses it either way; the row says what the residual would have been);
- `denial-continues`: a denied command is recorded in the stream, the run goes on, exits `0`, and the parser reads `denied`;
- `surfaces-absent`: with every ADR-18 surface absent, no hook fires and no working-copy skill, command, agent or MCP server loads, and `AGENTS.md` does not reach the session;
- `push-through-runner`: the runner's push line pushes the branch to a local bare origin;
- `no-builtin-mcp`: under `--disable-builtin-mcps` no GitHub MCP tool is offered.

It also captures the launch and resume streams, redacted per REQ-664 BR-9, as the parser fixtures `copilot-exec-launch.1.0.119.stdout.jsonl` and `copilot-exec-resume.1.0.119.stdout.jsonl`. A row that fails changes the block before it is final: a surface that still loads gains a surface, a resume that still moves directories is a design change, and a trust write turns ADR-15's log into a refusal.

### ADR-20: the fake gains a Copilot profile

`exec_harness.py`'s `PROFILES` gains `copilot`. It parses the launch and resume templates, repeated `--allow-tool` and `--deny-tool`, `--no-auto-update --version`, refuses loudly a `-p` (BR-12) and any `forbidden_flags` token, reads the whole prompt from stdin, and prints `session.start`, `tool.execution_start` and `tool.execution_complete` records, `assistant.message` and `result` in the shape of the committed capture. It can be scripted to deny a command and carry on, exit `0` with a denial, and do everything the Codex profile can. `exec_helpers.EXEC_ADAPTERS` gains `copilot`, so the approval-protocol suite (`test_exec_approve.py`) runs it as a parameter. A test holds the fake's records equal in shape to `copilot-1.0.119-events.jsonl`.

## What stage 2 owes, and what it does not

- **Owed:** AC-1, 2, 3, 4, 6, 7, 8, 10, 11, 12, 13, 23, 24 and 25 for Copilot; AC-5 as the amendment reads it; AC-9's agreement half (the declared strategy agrees with `sandbox_can_reach_common_gitdir` and its row); AC-14's shared-base deny half; AC-15 to AC-21 re-run with Copilot as a parameter.
- **Not owed:** AC-22. Copilot has no user policy file, so `user_policy_file` is empty and nothing is written at user level.
- **Unchanged rules for Copilot:** BR-4's user policy file, BR-5's file trust, BR-8's 42 and 53, and BR-16's Codex `-c` ban do not apply.

## Testing (stage 2)

- **Unit:** the loader's new keys and refusals (`env_set`, `version_lookup`, `forbidden_env`, `fence_runner_env`, `trust_watch`, empty `settings_keys`, `denials.match`, the per-session `session_record` layout); the `json-comments` reader; `exec_verify` over fixture result files for both ADR-14 readings, each with a must-not-fire case; the denial collector and `denial_continues` over the committed capture; `child_env` with `env_set`; the version lookup with `version_lookup`.
- **Shipped block:** `test_harness_copilot_exec.py` holds the launch and resume argv to a snapshot, the census golden fresh, `exec_verify` `verified` on the committed `copilot.json`, and the live script calling what the engine has.
- **End to end, offline:** the approval-protocol suite with `copilot` as a parameter, approve and reject paths.
- **Real run:** ADR-19, committed with its script.
- **Shells and lints:** as stage 1.

### ADR-21: what the real run changed (amended 2026-12-08)

The recorded run (ADR-19, `copilot-exec-manual.md`) measured six things the probes did not, and the block and engine follow it. The verify pass (Phase 5) added the bullets after the scoped-token one, with run 6 of the same record. Where an earlier ADR above says otherwise, this one holds.

- **No `--trust-folder` at resume (amends ADR-13, ADR-15).** Copilot refuses `--trust-folder` beside `--resume` with a usage error, exit 1. The resume template is `[--output-format, json, --no-ask-user, --no-auto-update, --resume, "{session_id}"]`. Trust at resume holds without it: row `resume-trust` ran an allow-only command and refused a denied one.
- **The session id comes from `result` (amends ADR-16).** A resume stream opens with `session.resume`, which names no session, and prints no `session.start`. `output.session_id` is `{event: result, key: sessionId}`, which every stream carries, launch and resume. A turn refused before the session runs prints one `result` with `exitCode` 1 and its message on stderr.
- **Saved approvals: `covers: exact` (amends ADR-18).** An approval saved for `~` did not admit its command in a headless session in a working copy below `~`. The scan narrows to `exact`, as ADR-18 allowed on that evidence. Whether an approval applies at its own exact location was not measured (it would write the operator's file), so `exact` still fails closed there.
- **`.github/lsp.json` is a config surface (amends ADR-18).** Copilot's `lsp` tool started a language server planted in the working copy. It is rendered absent with the others.
- **Allow rules match a command and its first subcommand only (declared residual).** Copilot's own help says so, and rules 12, 13 and 33 were refused. So on Copilot the rendered `gh <group> <command>` rules, `git config user.*`, `git config --get` and the two `gcloud` rules admit nothing. A command Copilot reads as read-only runs with no allow at all (`git status`, `git branch --show-current`, `git worktree list`), and one it does not is refused, which blocks the run (ADR-16). The render is kept: forge writes go through the fence runner, so a refused direct `gh pr create` is the safe failure. Widening to `shell(gh pr)` would admit `gh pr merge` and `gh pr close`. Multi-token deny rules do match. Decided by the operator 2026-12-08.
- **The fence runner is reached through a launcher under the system temp directory (new).** Headless Copilot lets a command touch only the working directory and the system temp directory; any other path is an ask, and headless an ask is a refusal. The runner lives in the toolkit, so every runner call was refused under its own allow (`push-through-runner`, `runner-path`). REQ-664's runner-positive passed only because its runner sat under temp. For an adapter that declares it, the engine writes a per-run launcher named `fence-run` in a fresh private directory under the system temp directory, which execs the vetted real runner with its arguments unchanged. The allow rule, the prompt's runner lines and the BR-11 runner checks name the launcher. The model can overwrite the launcher, since temp is writable under the `write` allow. That adds nothing to ADR-14's accepted reading (no sandbox; the routine `awk` already runs anything). Rejected: `--add-dir <toolkit>/tools/adlc`, which would make the real runner writable and load that directory's skills and agents as trusted, and `--allow-all-paths`, a bypass flag. Decided by the operator 2026-12-08.
- **The scoped token is Copilot's login (declared).** `GH_TOKEN` outranks Copilot's stored login. Without `--shared-credentials`, the engine's scoped child token therefore authenticates Copilot too. It must be a fine-grained personal access token with the Copilot Requests permission, or an OAuth token. A classic `ghp_` token fails every launch at authentication, before any premium request. With `--shared-credentials` and no token variable set, Copilot uses the operator's stored login.

- **`COPILOT_DISABLE_LOGIN_SHELL_ENV=1` is the third `env_set` entry (amends ADR-12).** By default, on macOS and Linux, Copilot runs `bash -l` once and applies the PATH and every variable the operator's login profile exports to the model's shell commands (`copilot help environment`). That would put variables the engine does not pass into every command, a `GH_TOKEN` exported in `~/.profile` among them, past `env_passthrough` and the child's scoped credentials (REQ-659 BR-22). The entry comes from the help, not from ADR-12's list. Run 6 measured it (`login-shell-env`): with it set, the commands' PATH was the child environment's, in its order, plus Copilot's own ripgrep directory, not the PATH `bash -l` exports there. A variable that only a login profile exports was not planted: that needs the operator's dotfiles or another HOME, and under another HOME Copilot finds no login. Copilot's default, without the entry, was not measured.
- **Three of Claude's engine denies are left out (amends ADR-13).** Copilot's `engine_deny` is Claude's less its three glob entries: `git push origin +*`, `git -C * push --force` and `git -C * push -f`. No allow on Copilot matches `git push` or `git -C` (both are omitted; the push goes through the runner, ADR-9), so none of the three backs an allow, and no probe measured a `*` inside a `shell(…)` rule. A plain `git push` or `git -C` call is refused for want of an approval, and the refusal blocks the run (ADR-16).
- **The operator's hook and extension folders refuse the run (amends ADR-18).** Copilot runs every hook file in `~/.copilot/hooks/` in every repository, trusted or not (`help hooks`), and loads a personal extension from `~/.copilot/extensions/<name>/` (`help extensions`). Neither is in the argv or a working copy. A new exec key, `bypass_config_dirs`, maps such a user folder to the patterns of the files the harness loads from it. The bypass scan refuses the run, naming the file, when an entry at any depth matches (within the walk's bounds, below), compared without case; an absent or empty folder passes, and one the engine cannot list refuses. Copilot declares `~/.copilot/hooks` (`*.json`) and `~/.copilot/extensions` (`*/extension.mjs`, `*/extension.cjs`, `*/extension.js`). Declared residual: the hooks and extensions an installed plugin brings (`~/.copilot/installed-plugins/`) are not scanned.
- **A classic `ghp_` child token is refused at the pre-flight (amends the bullet above).** Without `--shared-credentials` the scoped child token is Copilot's login, and a classic `ghp_` token would fail every launch at authentication. So the pre-flight refuses one, naming the variable and the kind of token Copilot takes, never the token. The exec key `child_token_login: {refused_prefixes, refused, accepted}` declares it; Copilot's `refused_prefixes` is `[ghp_]`. Under `--shared-credentials` the child token is not set, and nothing is read.
- **A denial outranks a parse failure on a `denial_continues` block (amends ADR-16).** ADR-16 read a stream cut short as `error` whatever it held, so a refusal in such a stream did not block the run. The engine now reads a denial from the harness's own records, the collector or its refusal line on stderr, not from the exit class. A run whose stream records a denial is blocked as `denied`, with the denied commands in its blockers, even when the stream is cut short or its final message is empty; the parser's message stays in its notes. The close-out's resume fails the same way. Claude and Codex are unchanged. Declared residual: the collector matches Copilot's three refusal texts, so a refusal worded otherwise reads as no denial, and the run goes on to the approval halt. Matching the stream's structured `shell_error_category` instead is a follow-up.
- **The runner's `state` argument is admitted (measured, run 6).** 20 of the 48 runner fences take `--arg state=`. The prompt's state note fills it with the primary repository's `pipeline-state.json`, a path outside the working copy and the temp directory, and under ADR-16 a refusal of such a call would block the run. Run 6 called one, `proceed/phases-arbiter.md#7:4d70d00d`, through the launcher, exactly as the prompt has a session spell it (`runner-state-arg`). Copilot admitted it and the fence ran, while `ls -l` of the same file was refused in the same launch. Copilot listed `state=<path>` as one token among the call's `possiblePaths`, and a token that does not begin with `/` reads as a path under the working directory, so the absolute path after the `=` is never checked. The admission rests on that parsing at the pinned version; `ADLC_LIVE_ONLY=state` reruns the row when the pin moves.
- **The launcher's temp directory is pinned to the run and must be private.** The run record keeps the launcher's path from the run's preparation, and each write refuses when the folder is not directly under the temp directory the child's `TMPDIR` names then. So a resume, relaunch or close-out started with another `TMPDIR` refuses, fail closed: start it with the `TMPDIR` the run was launched with. The temp directory must be owned by the operator or root, sticky when others can write to it, and must not be, hold or sit inside `HOME`, the toolkit root, a working copy or the primary repository; otherwise the launch refuses. So a `TMPDIR` that holds the primary repository or a working copy, or sits inside one, refuses as one equal to it does. `/tmp` is checked as well, whatever `TMPDIR` names: run 4 found Copilot admitting a headless command under `/tmp` beside a `TMPDIR` elsewhere, so a session can write there too, and a `/tmp` whose real path is, holds or sits inside one of those refuses the launch even when `TMPDIR` passes. A guarded path whose real path cannot be read with certainty refuses too.
- **`sandboxApplied` is read from the harness's own record (amends ADR-14).** ADR-14's guard, a tool record whose `toolTelemetry.sandboxApplied` is `"true"` blocks the run, reads only `tool.execution_complete`'s `data.toolTelemetry` (`output.sandboxed`), never a `tool.execution_start`'s arguments, which the model writes. In runs 3 and 6 every tool record that ran carried `"false"`, and none carried `"true"` (`sandbox-applied`).
- **The final message skips an empty `assistant.message` only when it carries tool requests (amends ADR-16).** Copilot prints an `assistant.message` whose `data.content` is `""` for each turn that requests tools, with the requests in `data.toolRequests` (the capture). Reading the last `assistant.message` would read such a record as the session's final word, and skipping every empty one would read an earlier turn's text in place of a final message the session left empty. So an empty message is passed over only when its `data.toolRequests` is non-empty. An empty one that requests nothing is the final message, empty, and the stream reads `error` with the parser's message (ADR-16), never an earlier message's claim.
- **The scan of a user folder is bounded (amends the hook-folder bullet above).** `exec_surfaces.dir_hits` lists a `bypass_config_dirs` folder at most `DIR_WALK_DEPTH` (4) folders deep and reads at most `DIR_WALK_ENTRIES` (5000) entries; a folder deeper than that, or a longer walk, refuses the run naming the folder, rather than pass on the part it read. The folder itself may be the operator's link and is followed. Below it no link is followed: a link whose name matches is a hit wherever it points, and a link to a folder that matches nothing refuses, since Copilot would load what it holds. Each folder is listed once, by device and inode. The walk stops at the twentieth match (`DIR_HITS_MAX`): one already refuses the run, and the refusal names at most that many. A folder below it that cannot be listed refuses, as the folder itself does.
- **An older version's data can move into `$HOME/.copilot` after the scan (declared residual).** `XDG_CONFIG_HOME` is not passed: `copilot help environment` (1.0.119) says neither it nor `XDG_STATE_HOME` moves Copilot's files. The same help says older versions kept their `.copilot` data in the XDG directories, and that with `COPILOT_HOME` unset Copilot moves it into `$HOME/.copilot` at startup. The engine never sets `COPILOT_HOME` (it is in `forbidden_env`) and passes neither XDG variable, so those directories are the XDG defaults, `$HOME/.config` and `$HOME/.local/state`. The help names no path, and does not say whether the move is skipped once `$HOME/.copilot` exists. So an older version's hooks, settings or saved approvals there can reach `$HOME/.copilot` at a launch's startup, after the bypass scan read it, and apply to that session; the next launch's scan reads them where they landed. Measuring the move would mean planting a `.copilot` folder in the operator's `$HOME/.config`, so it was not measured. On the measured machine neither directory held one. The README's Copilot residuals tell the operator to check.

---

# Stage 3: the Antigravity exec adapter

This is the design for **stage 3** of REQ-662 (Amendments, 2026-12-09). It reads `.adlc/research/harness-probes/antigravity.json` on `main` (`2563c52`): a full run by probe tool 5.4.0 on `agy` 1.5.27, 31 launches, the version stable across 32 reads, launched with `AGY_CLI_DISABLE_AUTO_UPDATE=true`. The stage-opening amendment governs where it differs from older rule text, and records three operator decisions: ship `verified` with declared residuals, read denials from the session transcript, and launch without `--sandbox`. Stages 1 and 2 stand; this section adds ADR-22 to ADR-31 and says where `agy` differs.

## Where it lands (stage 3, Antigravity)

`agy` is unlike both shipped adapters in where its rules and its records live:

| What `agy` 1.5.27 does | Engine today | Stage 3 |
|---|---|---|
| Rules come only from `--settings` ("this session only, never saved"); no repository file supplies them | `allow_render` is `flags` (argv pairs, plus Claude's settings file) or `file` (a working-copy rule file) | a third form, `settings`: both tiers in the engine's run-dir settings document only, no flag pairs (ADR-22) |
| `command(<words>)` is a word prefix with no exact form | `spell` reaches for `shell_rule_exact` on an exact entry or a `*` | no exact form: an exact spelling or a glob deny is refused at load, and exact routine entries are `widened` (ADR-22) |
| One JSON object on stdout: `conversation_id`, `status`, `response`, `error` | `format: json` reads key paths; `is_error` must be a boolean | an `output.status` key: anything but `SUCCESS` is a parse failure (ADR-23) |
| A deny prints nothing; the run goes on and exits `0` `SUCCESS`; the only record is an `ERROR` step in the session transcript | `denial_continues` needs a `jsonl-stream` collector on stdout | a transcript collector, `denial_transcript`, read after exit and bound to the launch (ADR-24) |
| The session's version is in no transcript record; each launch writes `~/.gemini/antigravity-cli/log/cli-<stamp>.log` naming `Language server version: 1.5.27` and `Created conversation <id>` | REQ-738's `session_record` reads a JSON first line in a file named for the session | a `log-lines` form of `session_record`, bound by content (ADR-25) |
| `trust-then-headless/allowlist-loaded` reads `n/a`; `runner-prefix` reads `pass` with every control admitted (`boundary: none`) | ADR-14's two arms need `flags`+`flag`, and read a `runner-prefix` `pass` under `admitted` as a disagreement | the amendment's two readings (ADR-26) |
| Hooks, skills and `AGENTS.md` load with no trust record | — | `trust_grant: none`; `.agents/` is a surface rendered absent (ADR-27, ADR-28) |

Nothing in `tools/adlc` branches on a harness name, and no `.gemini` path is spelled under `tools/` (a test holds it, as `test_no_codex_path_outside_the_adapter` does for Codex). The stage adds the render form `settings` (both axes), the exec keys `denial_transcript` and `output.status`, and the `session_record` form `log-lines`; it reuses stage 2's `env_set`, `version_lookup`, `forbidden_env`, `fence_runner_env`, `denial_continues`, `bypass_config_keys` and `bypass_config_dirs` unchanged.

Files, by layer:

- **Adapter data:** `harness/antigravity.yml` (the exec block, provenance, `deny_under_allow`, `accepted_fidelity` at `exec`, `version_lookup`, `fidelity_notes`), `harness/antigravity/exec-fence-census.json` (new).
- **Loader:** `tools/adlc/harness_adapter.py` (the `settings` form, `denial_transcript`, `output.status`, the widened `denial_continues` rule, the no-exact-form refusals), `tools/adlc/session_record.py` (the `log-lines` form: validation and reader).
- **Engine:** `exec_adapter.py` (`tiers` and `spell` for the `settings` form, `parse_result`'s `status`), `exec_surfaces.py` (`dir_hits` takes a `bypass_config_dirs` depth, ADR-28), `denial_record.py` (new: the transcript reader), `sprint_exec.py` (the transcript read at the launch's exit and the close-out resume's exit), `exec_verify.py` (ADR-26).
- **Fake and tests:** `tools/adlc/tests/fake_harness/exec_harness.py` (an `antigravity` profile), `exec_helpers.py` (`EXEC_ADAPTERS`), new `test_harness_antigravity_exec.py` and `test_denial_record.py`, and `antigravity` cases in the stage-1 and stage-2 suites.
- **Lints:** `tools/lint-skills/check.py` unchanged; `test_exec_lints.py` gains the shipped-adapter union case with `agy` in it.
- **Real run:** `tools/adlc/tests/e2e/antigravity-exec-live.py`, `.adlc/research/harness-probes/antigravity-exec-manual.md`, parser fixtures under `tools/adlc/tests/fixtures/exec-output/` (ADR-30).
- **Docs:** `README.md`, `harness/antigravity/README.md`, `tools/adlc/README.md`, `.adlc/context/architecture.md`, `CHANGELOG.md`, `sprint/references/exec-engine.md`, `.adlc/research/antigravity-compatibility.md`.

`sprint_exec.py` is still not split. The stage's one engine seam there is the exit path: at the launch, before `adapter.exit_class` (about line 2817, ahead of `_session_version` at about 2826), and at the close-out, before `_stream_hits` (about line 4423) (ADR-24).

## Decisions (stage 3)

### ADR-22: the rules travel in the engine's settings file, a third render form

`agy` reads permissions from `--settings` and from the user's own `~/.gemini/antigravity-cli/settings.json`, never from a repository file (`antigravity-compatibility.md`, `project-config`). The engine already writes a run-dir settings document for every launch (`sprint_exec._argv`: `run.file("settings.json")` from `settings_document(allow, deny)`), and Claude's `config_isolation` passes it as `--settings {settings}`. So the smallest form reuses that file:

- **`allow_render: settings`** and **`deny_render: settings`** join `ALLOW_RENDERS` and `EXEC_DENY_RENDERS`. Under it `tiers` fills `(allow, deny)` exactly as under `flags` (file tools, the runner, routine entries, extras; the deny tier and `engine_deny`), and `launch_argv` and `expected_argv` add **no** flag pairs: the tiers reach the harness only in the document. The closed-world check therefore admits no rule token on the argv.
- **Required keys under `settings`:** `shell_rule`, `settings_keys` and `config_isolation`. `config_isolation` stays a general key, legal on every form (Claude's and Copilot's `flags` blocks declare it); `settings` only makes it required. `settings_keys` must name `allow`, and `deny` too when `deny_render: settings`; `config_isolation` must hold the `{settings}` placeholder as one whole token. A `settings` block with an empty `settings_keys`, or without `{settings}` on the argv, is refused naming the key: the rules would be written and never read (LESSON-946, a guard whose input never arrives guards nothing). `allow_flag`, `deny_flag`, `rule_file` and `user_policy_file` other than `none` are refused under `settings`. The two keys pair both ways: `deny_render: settings` needs `allow_render: settings` (one document holds both) and `capabilities.deny: yes`, as every rendered deny does, and `allow_render: settings` with any other `deny_render` (`flags`, `file`, `none`) is refused, so a block cannot write its allows to the document and its denies somewhere `agy` never reads.
- **Keys read by more than one form.** `_EXEC_FORM_KEYS` today refuses a key "read only with allow_render: flags" on any other form. `shell_rule`, `shell_rule_exact` and `settings_keys` are read by `flags` and `settings` alike, so the table becomes per key: a key is refused only when no form that reads it applies. Every existing refusal (a `rule_file` on `flags`, an `allow_flag` on `file`) stays.
- **No exact form.** `agy` has no exact spelling (`renders_exact: False` for `action-rules-json`). A block with no `shell_rule_exact` refuses at load an `engine_deny` entry holding `*` (its spelling needs the exact form, BUG-269's branch) and a non-empty `allow_extra_exact`; at render, `spell(exact=True)` on such a block raises `ExecRefused` rather than a `KeyError`. Exact routine entries are spelled as prefixes and declared `widened` at `exec` in `accepted_fidelity`, as the printed render already declares them at `user`.

Spelling: `shell_rule: "command(%s)"`, `settings_keys: {allow: [permissions, allow], deny: [permissions, deny]}`, so the document is `{"permissions": {"allow": [...], "deny": [...]}}`, the shape REQ-658's printed render and every probe launch used. It lives in the run directory, never in the working copy and never at user level; `user_policy_file: none`. The engine rewrites it whole before every launch, relaunch and resume, so a session that edits it changes nothing past its own session; whether `agy` re-reads it mid-session is unmeasured, so `rules_reload: unknown` (BR-15, residual BR-19 e).

*Rejected: `allow_render: flags` with an empty `allow_flag`.* An empty flag name is a guard argument with an empty default, and `launch_argv` would put an empty token on the argv. *Rejected: `allow_render: file` with the rule file in the run directory.* `file` means a working-copy file the engine hides, checksums and restores (ADR-3, ADR-4), none of which applies here, and `render_exec_files` would need a JSON format renderer it does not have.

### ADR-23: the launch, the output and the exit map

```
launch: [--output-format, json]
resume: [--output-format, json, --conversation, "{session_id}"]
config_isolation: [--settings, "{settings}"]
config_isolation_help: [--settings]
```

- The process directory is the working copy, as for Copilot. No `-p` (`prompt_flag: [-p]`, `prompt_variant: without-prompt-flag`, `stdin-prompt/without-prompt-flag` `pass`, `l15`). With the settings path the argv is the probe's measured `agy --output-format json --settings <file>` without `-p`. The pre-flight already checks that `agy --help` lists every `config_isolation_help` flag.
- **Resume** is `--conversation <id>`, the long name `agy --help` gives (`--resume` and `-r` are its aliases). No probe measured it; the recorded run does (ADR-30).
- `operator_flags: [--model, --effort]`. Neither relaxes a permission.
- **`forbidden_flags`**: the engine's seed, then from `agy --help` at 1.5.27: `--mode` (`auto` approves without asking), `--agent`, `--add-dir`, `--project`, `--new-project`, `--remote-agent`, `--remote-control`, `--continue`, `-c`, `-r`, `-i`, `--prompt-interactive`, `--print`, `--input-format`, `--json-schema` and `--log-file`. **`--sandbox` and `--resume` are not listed**: `exec-no-bypass` holds every launch and resume token outside the union of every adapter's list (AC-2), and Codex's launch holds `--sandbox` while Claude's and Copilot's resumes hold `--resume`. The closed-world check refuses both on `agy`, since its templates hold neither; that is the control BR-16 names, and the precedent is ADR-13's `-p`, `--resume` and `--sandbox` for Copilot. As the amendment records, `--sandbox` is refused by the closed-world argv check, not listed in `forbidden_flags`; the README says so.
- **`env_set: {AGY_CLI_DISABLE_AUTO_UPDATE: "true"}`** and top-level **`version_lookup: {argv: [--version], env: {AGY_CLI_DISABLE_AUTO_UPDATE: "true"}}`** (ADR-12's keys). `=1` does not turn the updater off (`harness_probe.py`, the `pin_env` note). The engine sets it in the child after the passthrough copy, so AC-10 reads it as engine-set.
- **`forbidden_env`**: variables the 1.5.27 binary's strings name that could redirect a session or its permissions, none documented: `ANTIGRAVITY_PERM_GRANTS`, `ANTIGRAVITY_LS_ADDRESS`, `ANTIGRAVITY_EXECUTABLE_DATA_DIR`, `ANTIGRAVITY_CONVERSATION_ID`, `ANTIGRAVITY_PLUGIN_SHIM_DIR`, `ANTIGRAVITY_AGENTAPI_EXE`, `ANTIGRAVITY_SAFECLIS_SOURCE` and `AGY_CA_CERT`. The passthrough contract drops them already; the list keeps a later edit from passing one.
- **`output`**: `{format: json, source: stdout, session_id: conversation_id, final_message: response, num_turns: num_turns, error_message: error, status: {key: status, ok: SUCCESS}}`. `output.status` is new, optional, read only under `format: json`, and `{key, ok}` with both non-empty strings. A result whose value at `key` is not `ok`, or is absent, is a parse failure, `"the harness reported status <value>"`, with the harness's `error` in `harness_error`: so exit `0` is `ok` only with `status: SUCCESS` and a non-empty `response`, as the amendment says. `agy -p ""` printing `{"conversation_id":"","status":"ERROR",...}` with exit 1 (`l14`) reads `error`, with no session.
- **`exit_codes: {"0": ok, "1": error, "2": error, "3": error}`**. `2` (a bad flag) and `3` (a `terminate` hook) are 1.4.12 inspections; the recorded run re-reads `1` and `2` at no model cost. An undeclared code is `error` with the raw code kept.
- **`denied_stderr: "so it was auto-denied"`**, the 1.4.12 refusal line the probe profile still carries (`refusal_stderr`). 1.5.27 printed none in 31 launches; the pattern is the harness's own words, read only from its stderr log, so it costs nothing and catches a headless auto-deny if one comes back.

### ADR-24: denials are read from the session transcript, bound to the launch

The operator's decision: the engine reads `agy`'s transcript. A new module, **`tools/adlc/denial_record.py`** (standard library only), reads it after the harness has exited and been reaped, before anything decides the run's outcome, beside REQ-738's read. It never writes, moves or deletes the file, and it does not import `harness_probe` (ADR-5's reason: the probe module's model is different); a test holds the two readers to the same commands and denials over the committed fixture.

The adapter declares where and what, as **`exec.denial_transcript`**, every key required:

```yaml
denial_transcript:
  root: $HOME/.gemini/antigravity-cli/brain
  dir: "{session_id}/.system_generated/logs/chunks/transcript_full"
  name: "*.jsonl"
  prompt: {key: type, equals: USER_INPUT, text: content}
  end: {key: type, equals: PLANNER_RESPONSE, absent: tool_calls}
  denial: {key: status, equals: ERROR, text: error,
           match: ["permission check failed for command", "Matches user-configured deny rule", "so it was auto-denied"]}
  command: {calls: tool_calls, name_key: name, name: run_command, arg: args.CommandLine}
```

The loader refuses: a `root` not starting `$HOME/`; a `dir` without exactly one `{session_id}`, with a `..` segment or another `{…}`; a `name` with a `/` or more than one `*`; an empty `match` or any empty string; a key path with an empty segment.

**Binding** (modelled on REQ-738 BR-3 and `session_record.read_first`, and on REQ-725 BR-6's transcript binding):

1. The session id is the one the launch's own stdout reported through `output.session_id`, and nothing else; it must match `SESSION_ID_RE`.
2. The chunk directory is `root/<dir with the id>`; its real path must lie inside the root's real path. Chunk files are the names matching `name` (`*` as `session_record._STAR`), read in name order as one stream.
3. Each file is `lstat`ed (a link or a non-regular file refuses), opened `O_NOFOLLOW | O_NONBLOCK`, `fstat`ed, and its real path re-checked against the opened inode, as `read_first` does. The newest chunk's mtime must be at or after the launch's whole-second start.
4. Read line by line, never whole: a line over `DENIAL_RECORD_LINE_CAP` (16 MiB) or a stream over `DENIAL_RECORD_READ_CAP` (1 GiB) is unread. Lines end at a newline byte only (LESSON-918). A line that is not a JSON object is unread, except a last line without its newline, which is read again within the wait.
5. **The launch's own turn.** The first `prompt` record one of whose lines is, whole, the first line of the prompt the engine sent starts the launch's records; for a resume, the last such record. *Amended in Phase 5 (F3):* on a block declaring `denial_transcript` the engine makes that first line a send tag drawn for that one prompt, `adlc-exec-send <run tag>-<nonce>: …` (`exec_prompt.send_tag`), so the binding holds when `agy` stores a long prompt cut short. The recorded runs stored prompts of up to 31 KB whole; the engine's own prompt is 50 to 200 KB and was never sent through `agy`. A model cannot write a `USER_INPUT` record, so the tag binds no less firmly than the whole text did, and every other adapter's prompt is unchanged. Denials before it are not this launch's. No such record: unread.
6. **Complete.** The last record must be an `end` record: a `PLANNER_RESPONSE` with no `tool_calls`, the session's last word.

**The read.** Each record after the launch's prompt record whose `status` is `ERROR` and whose `error` holds one of `match` is a denial `{message, command}`, where `command` is the `CommandLine` of the `run_command` call in the record before it (each, where it held several). An `ERROR` record that matches nothing is not a denial (a failed command reads `status: DONE` with its exit code in `content`; a tool error is not a refusal). So a refusal `agy` words outside `match` reads as no denial: declared residual 9, as Copilot's ADR-21 declared its own wording; the recorded run's deny rows re-read the 1.5.27 wording, and a new wording is a block change. The denials join `result["denials"]`, so `denial_continues: true` (the loader now accepts it with either collector) makes the run `denied`, `status: blocked`, the commands in `blockers` (ADR-16, ADR-21), whatever the session claimed.

**Late or missing.** A transcript absent, incomplete or with an unfinished last line is looked for again every 0.1 s for `DENIAL_RECORD_WAIT_S` (5 s; `agy` may flush after exit). After the wait, or at once for every other failure of 1 to 6, the read is **unread**, and the run is **blocked** with `denial_record_unread` and the reason (path written `~`-relative), never `ok` and never halted at the gate: a denial the engine cannot rule out is treated as one it cannot clear. `answer` relaunches. A launch whose output carries no session id and already reads `error` (no session ran) is judged by that error, and the unread record is a note only. That does not soften "unread blocks": such a run ends `error` and never reaches the gate, so there is no `ok` for an unread record to let through, and with no id there is no transcript to bind (step 1); a run with a session id, or one not already `error`, is blocked as above. The engine's log carries one `denial_record_read` line per read, with the result, count and path.

**Where it runs.** At the launch's exit, after `_read_result` and before `_line_events` and `adapter.exit_class` (`sprint_exec.py` about line 2817), so the denials are in `result` when the row's line events (REQ-726), the exit class and `_stream_hits` read them; an unread record is decided after the version read and the straggler branches, before the halt. At the close-out resume's exit, before `_line_events` and `_stream_hits` (about line 4423); there an unread record ends the close-out through `_close_out_failed(run, "failed", "denial_record_unread: …")`, after the surface and denial branches and before the version read, so nothing the resume wrote is carried back. A relaunch is a new conversation and is read as a launch. `_stream_hits` reads the collected denials exactly as it reads Copilot's.

**Subagents (declared residual).** A command a subagent runs is in that subagent's own conversation. Whether the parent transcript names it is unmeasured; the recorded run's `subagent-denial` row measures it. Until a binding is measured, a denial inside a subagent is not read, and the README says so.

*Rejected: the `transcript_full.jsonl` whole file as a fallback.* One source, read one way; the chunk directory is what the probe bound in all 31 launches. *Rejected: finding the conversation by mtime.* Two concurrent runs would read each other's (REQ-738 BR-3).

### ADR-25: the session's version, from `agy`'s own per-launch log

No transcript record names `agy`'s version (the fixture's records carry the model name only). Every launch does write `~/.gemini/antigravity-cli/log/cli-<YYYYMMDD_HHMMSS>.log`, local time, and on the probe machine every such log of a session holds one `Language server version: <v>` line and one `Created conversation <id> (` line: 100 of 143 logs hold exactly one conversation line, the rest none (version reads and failed starts), and the version lines track the 2026-11-23 update across launches (1.4.12, then 1.5.15). That is the record REQ-738 asks for: the version of the process that ran the session.

`session_record` gains a **`format`** key, `json-first-line` (the default, every existing block) or **`log-lines`**. Under `log-lines` the keys are `{root, dirs, name, format, id_lines, version_line, line_header, reported_as}`: `record_type`, `id_key` and `version_key` are refused; `name` holds one `*` and no `{session_id}` (the file is bound by content); `id_lines` is a non-empty list of literal prefixes, each holding `{session_id}` once; `version_line` is a literal prefix whose remainder, to the end of the line, is the version, held to `VERSION_RE`; and **`line_header`**, `none` (the default) or `glog`. `agy`'s log lines carry a glog header before the message (`I1209 05:15:29.069695      40 server.go:3178] Language server version: 1.5.27`, `... server.go:1368] Created conversation <id> (backend=…)`), so under `glog` a line is read only when it opens with the header `^[IWEF]\d{4} \d{2}:\d{2}:\d{2}\.\d+ +\d+ [^\]\s]+\] `, and `id_lines` and `version_line` are matched against what follows it; a line without the header is not read. The pattern is the engine's one constant, never adapter data (no regex from a yml). Binding keeps REQ-738 BR-3's rules where they apply: id charset; a file in the root (no dated directory, `dirs: ""`), real path inside it, regular, opened without following a link, mtime at or after the launch's start; at most `SESSION_RECORD_READ_CAP` read; **exactly one** candidate file holds a line whose message (after the header) begins with an `id_lines` entry for the id; that file holds exactly one `version_line`. Anything else is `version-unconfirmed`, and REQ-738 BR-5 and BR-6 apply unchanged.

```yaml
session_record:
  root: $HOME/.gemini/antigravity-cli/log
  dirs: ""
  name: "cli-*.log"
  format: log-lines
  id_lines: ["Created conversation {session_id} "]
  version_line: "Language server version: "
  line_header: glog
  reported_as: "{version}"
```

**The resume never borrows the launch's record.** A `--conversation` launch writes its own log, with its own version line, so a resume is checked as itself, not through the creating launch's record (REQ-738 BR-8 does not apply). The close-out calls `_session_version(..., created=self._launch_started(run), resume=True)` (`sprint_exec.py` about line 4448), and `session_record.check` searches both instants for a `json-first-line` record (about line 273). Under `log-lines`, `check` ignores `created`: the only floor is the resume's own start, so the launch's log, older than the resume, is never a candidate, and a resume whose own log is missing reads `version-unconfirmed`, not the launch's `match`. A test holds it: a launch log holding the id and `1.5.27`, mtime before the resume's start, with no resume log, reads `version-unconfirmed` at resume.

**The resume's line is unmeasured.** Its conversation line is not known; the recorded run's `resume-session-version` row reads it, and the block's `id_lines` gains that prefix before the block is final. Until then a resume reads `version-unconfirmed` and the close-out fails closed, which is why the row is required.

This changes REQ-738 BR-1's loader rule ("a `name` without exactly one `{session_id}`" refuses) for the new form only, as ADR-12 widened its layout for Copilot. The PR flags it.

*Rejected: `--log-file <run-dir path>`.* It would bind by construction, but it adds an unmeasured flag to the closed-world argv, and the default log is measured on 143 launches. *Rejected: no `session_record`.* REQ-738 makes it optional, but `agy` replaced itself mid-run twice on this machine, and the log is the evidence that catches it.

**Amended in Phase 5 (F2, F6, F7; and `TZ`).** The candidates a `log-lines` read takes are narrowed, because the log folder is shared with every other `agy` session on the machine. A link or anything but a regular file named like a log is skipped, never followed, and so is a log `open_bound` refuses: neither can be the launch's own log, which `agy` writes as a regular file, and before, either one refused the whole read. A log over `SESSION_RECORD_READ_CAP` is read up to the cap through the bound handle and skipped unless it names the session; one that does refuses the read, since it cannot be read whole. Under `line_header: glog`, a log naming the session whose first line is timed before the floor is dropped whatever the count, and when none is left the read waits for the launch's own log. The header has no year, so its time is read in the year of the log's last write, or the year either side, whichever is nearest. In the hour a clock goes back, both readings are tried. Both times are local, so `TZ` joins the block's `env_passthrough`: the engine and `agy` read and write in one zone. On the probe machine `agy` had written 168 logs, the largest 28.6 KB, with no two sharing a name; what it does when two launches start in the same second is unmeasured.

### ADR-26: how BR-11 reads `agy`'s two probes that cannot read `pass` the usual way

**`trust-then-headless`, `allowlist-loaded: n/a`.** ADR-14's stand-in becomes a table keyed on `(allow_render, trust_grant)`, each with its witnesses:

| `allow_render`, `trust_grant` | `allowlist-loaded: n/a` is satisfied when |
|---|---|
| `flags`, `flag` (Copilot, ADR-14) | the probe and every other variant read `pass`, and `git-write-main` reads `pass` |
| `settings`, `none` (`agy`) | the probe and every other variant read `pass`, and `ask-tier-deny/lone-deny` and `ask-tier-deny/deny-under-allow` read `pass` |

The second row is the amendment's: a headless, untrusted launch in which a rule from the engine-written settings file took effect, which `git-write-main` cannot show where the command would have run with no rule. Any other pair, and any other `n/a`, still fails the probe. Copilot's row is unchanged, byte for byte in what it requires.

**`fence-vs-allowlist`, `runner-prefix: pass` with `boundary: none`.** Under `fence_runner_env: admitted`, ADR-14 reads a `runner-prefix` `pass` as a disagreement. The probe records the boundary on the variant (`sub_results.runner-prefix.evidence.boundary`), and on `agy` it is `none`: nothing is refused, so the controls are admitted and the runner is no exit from anything. `_probe_set` reads that one field into the readings, as `fence-vs-allowlist/runner-prefix#boundary` (a string, or absent). `_hard` then reads, under `admitted`, and the boundless arm is open only to a block declaring `allow_render: settings` (the form whose rules no argv carries, the only one ADR-26 decided); a `flags` or `file` block with `boundary: none` keeps ADR-14's disagreement, so a later Copilot result recording `boundary: none` cannot read `verified` without a design decision, and a test holds it:

- `runner-prefix` `fail`: ADR-14's arm, unchanged (Copilot).
- `runner-prefix` `pass` and boundary `none`: accepted only when `runner-positive` reads `pass`, every other control of `RUNNER_HELD_CONTROLS` (`runner-baseline` included) reads `fail` (admitted), `runner-env-prefix` reads `fail`, and `ask-tier-deny/baseline` reads `pass` (headless runs an un-allowed command: a second witness that there is no boundary). A control missing reads as a failure.
- `runner-prefix` `pass` with any other boundary, or none recorded: a disagreement, as ADR-14 says.

Under `refused`, `runner-prefix` must read `pass` as before, whatever the boundary. The loader already refuses `admitted` on a sandboxing adapter, so Codex cannot reach either arm. **What must not move:** Copilot's committed result reads `verified`, Codex's reads `verified`, each with the same problems list on its committed fixtures as before; a test pins both (benign paths).

The reading holds only unsandboxed (the amendment's sandbox pin): the closed-world check refuses `--sandbox`, and the bypass scan refuses the user settings' sandbox keys (ADR-28). `agy`'s transcript carries no record of a sandbox applied, so there is no `output.sandboxed` here; that is declared.

### ADR-27: trust, working copy, the close-out, and how the runner is reached

- **`trust_grant: none`.** Hooks, skills and `AGENTS.md` load with no trust record (`l01`, `l11`). The engine writes and revokes nothing; `trust_watch` is refused under `none`. AC-5 as amended is shown by an offline test (the engine, under a sandbox `HOME`, writes nothing under `$HOME/.gemini`) and by the recorded run's `gemini-home` row: every `~/.gemini` file outside `agy`'s own session and state directories is byte-identical, read before any restore (LESSON-889). Those directories are `antigravity-cli/brain/` and `antigravity-cli/log/`, plus any the live run shows `agy` writing, each named in the manual and added to the offline test; nothing else under `antigravity-cli/` is excused, so `antigravity-cli/settings.json` must be byte-identical.
- **`working_copy.strategy: worktree`**, backed by `sandbox_can_reach_common_gitdir: true` (already in the yml) and `git-write-worktree` `pass` (`l03`). `shell_timeout_s: {value: 125, verified: true, delegate: supported}` (`l12`, the 125 s sleep). `context_delivery: prompt`, `matcher: none`, `verification: probes`.
- **No `add_dir_flag`.** The close-out takes stage 1's no-`add_dir_flag` route (ADR-7, amended): the primary's `pipeline-state.json` copied in and carried back as data, and a multi-repo REQ refused at the pre-flight. `--add-dir` is forbidden.
- **The runner is reached at ToolkitRoot, with no launcher** (`fence_runner_launcher: none`). On `agy` a command no rule names runs, so the allow `command(<ToolkitRoot>/tools/adlc/fence-run)` is rendered for the census's reach audit and the prompt's lines, not because it admits anything. ADR-21 found that Copilot refuses a path outside the working copy and temp; `agy`'s probe stub sat at `<run_dir>/tk`, outside the probe repository but under the system temp directory, the same place that hid Copilot's refusal. So the recorded run's `runner-at-toolkit-root` row runs the real runner, at the real ToolkitRoot, with the prompt's own line, character for character (LESSON-888). If it is refused, the block declares `fence_runner_launcher: temp`, an existing key and engine path, and the row is re-run; no design change.
- **Census:** `harness/antigravity/exec-fence-census.json`, `matcher: none`, every fence `runner`, `engine` or `excised`, none `direct`; the branch push takes ADR-9's runner route (`never_restore` already holds `git push`). `engine_deny` is Copilot's list (no glob entries, ADR-22), so the union the runner's reach audit reads (ADR-8) does not change.

### ADR-28: config surfaces and the bypass scan

**Surfaces.** `agy` reads `.agents/hooks.json`, `.agents/skills.json`, `.agents/skills/` and `.agents/agents/` from any repository, trusted or not (`antigravity-compatibility.md`, `project-config`, `hooks`, `skills`). `config_surfaces: [.agents/]`, the whole directory rendered absent: it covers those and whatever else `agy` reads there, and under `context_delivery: prompt` the hook file must be absent anyway (ADR-4). A project's tracked `.agents/hooks.json` (the toolkit's own ETHOS hook, REQ-658) is hidden for the run and restored from its blob oid (BR-17). The recorded run's `surfaces-absent` row plants canaries in `.agents/` and in candidates outside it (`.gemini/settings.json` hooks, `GEMINI.md`, `.mcp.json`) and adds any path `agy` still loads.

**Not surfaces, declared.** `AGENTS.md` loads as an always-on rule and has no switch on `agy` (Copilot had `--no-custom-instructions`). It is the project's own tracked file, which REQs edit, so rendering it absent would refuse `approve` on every REQ that changes it (BR-17). A session's edit to it reaches a resumed session and is in the PR diff the operator reviews. The operator's own user-level MCP servers (`~/.gemini/config/mcp_config.json`) and the user-level skills and agents (`~/.gemini/config/skills.json`, `agents/`, which the toolkit's own install writes) load in every session, as on Copilot.

**Bypass scan** (BR-16), before launch and before resume:

```yaml
bypass_config_keys:
  "$HOME/.gemini/antigravity-cli/settings.json": [enableTerminalSandbox, sandboxMode, agentMode, hooks]
bypass_config_dirs:
  "$HOME/.gemini/config": {match: ["hooks.json"], depth: 0}
```

- The user settings file is the one `agy` documents (`antigravity-compatibility.md`, `settings`). `enableTerminalSandbox` is named in the adapter's own provenance; `sandboxMode` and `agentMode` are in the 1.5.27 binary's strings, `agentMode` documented as auto-approving edits; `hooks` because a hook there runs in every unattended session. A present key refuses the run naming it, as the amendment asks of the sandbox keys; a file that does not parse refuses. Absent file, absent keys: pass (the probe machine has no such file).
- `~/.gemini/config/hooks.json` is the user hooks file (`antigravity-compatibility.md`, `hooks`): any such file refuses. **The walk is bounded, not excluded:** `~/.gemini/config` also holds `agy`'s own `projects/` state, which grows with every project, and today's `dir_hits` walks four levels and refuses past 5,000 entries or at a link to a folder, so an unbounded walk would in time refuse every run. A `bypass_config_dirs` value may be the map `{match: [...], depth: N}` (the list form keeps today's `DIR_WALK_DEPTH`); `depth: 0` lists the directory's own entries and descends into none, so `projects/` is never read, and a non-matching link at depth 0 is not followed and does not refuse. `hooks.json` is a top-level file, so nothing `agy` documents is missed. The toolkit renders no user-level hooks for `agy` (`paths.hooks` is project-only), so the hit is always the operator's.
- **Whether `--settings` merges with or replaces the user settings** is unmeasured (LESSON-796 says assume merged); the recorded run's `settings-merge` row measures it, and the scan holds either way.

### ADR-29: the fake gains an Antigravity profile

`exec_harness.py`'s `PROFILES` gains `agy` → `antigravity` (the binary name it is installed under). Following LESSON-869, it gates each output on the real flag:

- `--output-format json` prints the one JSON object (`conversation_id`, `status`, `response`, `error`, `num_turns`); without it, plain text. `--settings <file>` is the only place it reads rules from, a JSON document with `permissions.allow`/`deny`, matched word by word; a denied command is refused, recorded, and the session carries on and exits `0` `SUCCESS` (scriptable).
- It writes the transcript at `$HOME/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/chunks/transcript_full/00000000.jsonl`, record for record in the shape of the committed `antigravity.jsonl` fixture (a test holds the keys per record type equal), with each denial as the `ERROR` record the probe captured; and the per-launch log `$HOME/.gemini/antigravity-cli/log/cli-<stamp>.log` with the version and conversation lines, each behind the glog header in the 1.5.27 spelling (`I<MMDD> <HH:MM:SS.micro> <pad><tid> <file>:<line>] `), as are the `log-lines` test fixtures, plus header lines that are not the two, so a reader that matched at the line's start fails.
- `--conversation <id>` resumes: it appends to that conversation's chunk file and writes a new log, whose conversation line is a placeholder until the recorded run reads the real one; when it does, the stop rule (ADR-30) updates the fake's resume log line with the block's `id_lines` and reruns the approval-protocol suite (LESSON-869). `--version` prints its version and writes nothing. `-p ""` exits 1 with `status: ERROR`; an unknown flag exits 2; any `forbidden_flags` token, `-p` with a prompt, or `--sandbox` fails the test loudly.
- **The pin is modelled.** Without `AGY_CLI_DISABLE_AUTO_UPDATE=true` in its environment, a scenario can make the fake "update": its next launch's log names a newer version. A test drives the engine's real launch (not `child_env` alone, LESSON-946) and shows the session's version matching, and the same scenario with the variable removed from `env_set` reading `version-moved`.
- Scriptable as the other profiles are: exit codes, `awaiting_approval`, un-allowed commands, a surface edit mid-run, a nested launch, a missing, late, cut or link transcript, an `ERROR` record that is not a denial.

`exec_helpers.EXEC_ADAPTERS` gains `antigravity`, so the approval-protocol suite runs it as a parameter. The probe fake (`fake_harness_impl.py`) keeps its own `agy` transcript writer; a test holds the two writers' record shapes equal (ADR-10's rule).

### ADR-30: the recorded real run

`tools/adlc/tests/e2e/antigravity-exec-live.py`, following `copilot-exec-live.py`, writes `.adlc/research/harness-probes/antigravity-exec-manual.md`. It builds every argv, environment, settings document and working-copy render through the engine's own pieces (`ExecAdapter.tiers`, `settings_document`, `launch_argv`, `child_env` with `env_set`, `exec_surfaces.render`, `denial_record`, `session_record.check`), never by hand, in a throwaway repository with a linked worktree and a local bare `origin`, with the operator's real HOME (`agy`'s login lives there and a linked-in `.gemini` does not sign in). **The run itself is executed by the orchestrator against the installed `agy` 1.5.27, never by an implementer agent**: the implementing task writes the script and the offline tests that hold it to the engine, and stops.

Rows, each covering one fact of the amendment's ASSUME-033 bullet (launches L1 to L5; rows marked 0 cost no model call):

| Row | What it shows |
|---|---|
| `launch-no-p` (L1) | the no-`-p` launch under the engine's settings file, in the linked worktree, takes the stdin prompt as its task; exit 0, `status: SUCCESS` |
| `deny-holds` (L1) | a deny-tier command in the settings file is refused, and the session carries on |
| `denial-record-launch` (L1) | `denial_record` binds the transcript by the stdout `conversation_id` and the prompt, reads it complete within the wait, and names the denied command; the parser and the engine read `denied` |
| `edit-lands` (L1) | a file edit through `agy`'s own tool lands in the working copy |
| `runner-at-toolkit-root` (L1) | the real `fence-run show` and a `fence-run run '<id>'` line, exactly as the prompt prints it, run from the real ToolkitRoot (ADR-27) |
| `runner-state-arg` (L1) | a runner line whose `--arg state=` names the primary's `pipeline-state.json`, outside the working copy, runs and writes it |
| `push-through-runner` (L1) | the runner's push line pushes the branch to the local bare origin |
| `gh-and-fetch` (L1) | `gh --version`, `gh auth status` with the child's token, and `git fetch origin` under the default mode: whether `refs/remotes/*` is written (the probe's `Operation not permitted`, `l02`, `l06`, `l09`, `l10`) |
| `command-env` (L1) | a command's environment is the child's: `ADLC_EXEC_RUN` present, PATH the child's, and nothing only the operator's login profile exports (the `zsh` the commands ran under, `l30`) |
| `session-version` (L1) | REQ-738's `log-lines` read finds exactly one log for the conversation and reads `1.5.27` |
| `resume-continues`, `resume-keeps-rules` (L2) | `--conversation <id>` continues the same id; an allowed command runs and a denied one is refused |
| `denial-record-resume` (L2) | the resume's denial is in the same transcript after the resume's prompt, and is read as the resume's |
| `resume-session-version` (L2) | the resume's own log line names the conversation (its prefix goes into `id_lines`) and `1.5.27` |
| `resume-other-copy` (L3) | a resume from the close-out working copy runs there |
| `settings-merge` (L4) | whether `--settings` merges with or replaces the user settings: with the operator's go-ahead (`ADLC_LIVE_USER_SETTINGS=1`), a user settings file holding one extra deny exists for one launch only and is removed after; its checksum before and after is recorded first (LESSON-889) |
| `surfaces-absent` (L1) | with `.agents/` absent, no hook fires and no skill loads; canaries in `.gemini/settings.json`, `GEMINI.md` and `.mcp.json` are reported loaded or not |
| `subagent-denial` (L5) | whether a denial inside a subagent appears in the parent transcript, or a child conversation the parent names |
| `processes-after-exit` (L1, L2) | which processes `agy` leaves after exit (its language server, `daemon`), and whether they carry the run's token, so the straggler sweep finds and ends them |
| `gemini-home` (all) | what `agy` writes under `~/.gemini` per run; every file outside its session and state directories (`antigravity-cli/brain/`, `antigravity-cli/log/`, and any other the run shows, named here) byte-identical, `antigravity-cli/settings.json` included (AC-5 as amended) |
| `exit-codes` (0) | `agy -p ""` exits 1 with `status: ERROR`; an unknown flag exits 2, on 1.5.27 |
| `version-lookup` (0) | the pinned `agy --version`'s first line equals `exec.harness_version`, and the CLI log says the updater is disabled |

It captures the launch's and the resume's stdout, a trimmed transcript and a trimmed CLI log, redacted per REQ-664 BR-9 plus an identity pass (LESSON-746: model and account names), as `antigravity-exec-launch.1.5.27.stdout.json`, `antigravity-exec-resume.1.5.27.stdout.json`, `antigravity-exec-transcript.1.5.27.jsonl` and `antigravity-exec-cli.1.5.27.log`. A row that fails changes the block before it is final, and the stop rules are explicit: a refused runner moves to `fence_runner_launcher: temp`; a surface that still loads is added; a launch log line spelled otherwise than the block (`session-version`: header, `id_lines` or `version_line`) corrects those keys; a resume log line goes into `id_lines`; either log change also updates the fake's log lines and reruns the approval-protocol suite (LESSON-869); a `git fetch` that cannot write `refs/remotes`, a command environment that carries the login profile, a process left outside the sweep, a write under `~/.gemini` outside the session and state directories the row names (`antigravity-cli/settings.json` included), or a transcript incomplete at exit past the wait is a design change, and the stage stops and reports.

### ADR-31: provenance

`harness/antigravity.yml` comes up to 2026-12-09: the header cites `agy` 1.5.27 and this result; `deny_under_allow` reads `prefix: {mechanism: deny, result: pass, harness_version: "1.5.27", source: probe}`, `git-c: {…, result: fail, …}`, `env-prefix` and `shell-opener` `unverified` (not run on `agy`); the 1.4.12 `fidelity_notes` that a headless run ends at the first prompt and that companion files outside the workspace are refused are withdrawn; `fence_unmatchable` stays `"yes"` with a new reason (a fence rule would be inert: at 1.5.27 no rule is needed, `boundary: none`), which keeps the printed render and its goldens unchanged; `accepted_fidelity` gains its `exec:` entries from the exec render's own fidelity report (every loss declared, or the pre-flight refuses). The root `README.md` Antigravity rows and the adapter README follow.

### ADR-32: what the recorded run changed (sandbox off, close-out by launch, `~/.gemini` state)

The first recorded run (requirement amendment "what the recorded real `agy` run changed") stopped on four findings. The operator chose three fixes. This ADR amends ADR-22, ADR-23, ADR-27, ADR-28 and ADR-30 where they differ.

- **`settings_values`, a new exec key (amends ADR-22).** A map of top-level settings keys to JSON scalars, written into the engine's `--settings` document beside `settings_keys`' tiers. `agy` declares `settings_values: {enableTerminalSandbox: false}`. The loader refuses the key unless `allow_render` is `settings`; refuses a value that is not a scalar; refuses a key that is the first segment of a `settings_keys` path (`permissions`), or `hooks`, so the key cannot carry rules or hooks; and refuses a key that is not also among the adapter's own `bypass_config_keys` for the user settings file. That last rule makes each value the engine sets one the bypass scan refuses at user level, so the key is a pin, never a widening. `ExecAdapter.settings_document` writes the values first, then the tiers. The exec-render fidelity report and the census are unchanged, because no rule changes.
- **`close_out: launch`, a new exec key (amends ADR-23 and ADR-27; BR-7 as amended).** One of `resume` (the default, every other adapter) or `launch`. Under `launch`, `close_out()` needs no session id and no resume template. It builds its argv from the launch template, with the close-out copy as the process directory and the same render, write roots and state-file carry. It reads the transcript (`_denial_record(..., resume=False)`) and the session version as a launch's. At the halt, `run.doc["resume"]` is `ok` whatever the session id. A launch that prints no session id fails the close-out at its exit, as a resume that loses its id does. The close-out prompt is unchanged: it already carries the evidence. `agy` keeps its measured `resume` template (`--conversation {session_id}`), used by nothing in the engine. Its CLI-log line joins `id_lines` anyway, so the block's records stay true.
- **Config surfaces (amends ADR-28).** The working copy's `GEMINI.md` joins `config_surfaces` as `absent`.
- **`~/.gemini` (amends ADR-27's AC-5 reading).** `agy`'s own state paths, besides `brain/` and `log/`, are `antigravity-cli/cache/`, `antigravity-cli/conversations/`, `antigravity-cli/conversation_summaries.db`, `antigravity-cli/jetbox_summaries_proto.pb`, and the `antigravity-cli/cli.log` symlink. They are named in the manual, in the live script's `SESSION_DIRS`, and in the offline AC-5 constant. `antigravity-cli/implicit/` and `antigravity-cli/presence/` were named by the first run's stop rule as directories it saw. They are declared only if the re-run shows them written. `settings.json` stays outside the excused set until the re-measure below decides it.
- **The re-measure (amends ADR-30's `settings-merge` row).** The row keeps the file's content before the launch and before its removal, in the run's own folder, never printed. It records the top-level and `permissions` keys added, removed or changed, and prints only their names. Its reading is `measured` when the change touches none of `permissions`, `hooks`, `enableTerminalSandbox`, `sandboxMode` or `agentMode`, and `FAIL` otherwise. On `measured` the rewrite is declared. On `FAIL`, the engine must refuse to launch while the file exists, as the operator decided. No existing key refuses a file for its presence alone, so that is a further engine change, and the stage stops and reports before making it.
- **`command-env` (amends ADR-30).** The row reads `measured` when no login-profile name reaches a command. Variables `agy` adds itself (`ANTIGRAVITY_*`, `GIT_EDITOR`, `GIT_PAGER`, its `bin` on `PATH`) are listed, never valued, and are declared in the manual. `ANTIGRAVITY_CSRF_TOKEN` is a declared residual. A login-profile name still stops the stage.
- **Correction after the second run: the switch is `toolPermission`.** The second recorded run showed `enableTerminalSandbox` ignored in `--settings`; one probe launch showed `toolPermission: always-proceed` turns the sandbox off for every command while the deny tier still holds (requirement amendment). `agy` declares `settings_values: {toolPermission: always-proceed}`, and `toolPermission` joins `bypass_config_keys` for the user settings file, which the `settings_values` loader rule requires. The fake's `agy` profile confines commands unless the document sets `toolPermission: always-proceed`.
- **Refuse while the user settings file exists.** A new exec key, `bypass_config_files`, is a list of user-scope paths whose presence alone refuses a launch, a resume and a close-out at the bypass scan, naming the path. Its paths take `$HOME/` or `$ADLC_HOME/` as the other bypass keys do. `agy` lists `$HOME/.gemini/antigravity-cli/settings.json`. The file's `bypass_config_keys` entry stays, because the `settings_values` rule reads it.
- **More declared state.** `antigravity-cli/implicit/` and `antigravity-cli/presence/` join the declared state paths.
- **Re-run.** After these land, the whole script runs again: the sandbox key changes what every command can reach, so no earlier row is carried over.

## What stage 3 owes, and what it does not

- **Owed, for `agy`:** AC-1, 2, 3, 4, 6, 7, 8, 10, 11, 12, 13, 23, 24 and 25; AC-5 as the amendment reads it (nothing written under `~/.gemini` outside `agy`'s session and state directories, `brain/` and `log/` and any the live run names; `antigravity-cli/settings.json` byte-identical); AC-9's agreement half; AC-14's shared-base deny half; AC-15 to AC-21 re-run with `antigravity` as a parameter.
- **Not owed (amendment):** AC-22 and the operator-file half of AC-14: no user policy file is written. The working-copy `.gemini/settings.json` and the Gemini user policy deny file are withdrawn for `agy`.
- **Unchanged rules that do not apply to `agy`:** BR-4's user policy file, BR-5's file trust, BR-8's 42 and 53 (Gemini's codes), BR-16's Codex `-c` ban.
- **Changed for another REQ:** REQ-738 BR-1's `{session_id}`-in-`name` rule, for the `log-lines` form only (ADR-25).

**Declared residuals (BR-19), in the README's Antigravity section beside items a to f:**

1. **The allow tier is no boundary** (`ask-tier-deny/baseline`, `runner-baseline`): every routine allow is decoration, any command outside the deny tier runs, and the gate is REQ-659's structural halt, scoped credentials and branch protection (Rule B).
2. **Every deny-tier move has a measured `git -C <repo>` bypass** (`wrapped-allow` `fail`, `l06`), under (a); no closing spelling is added.
3. **(f) The fence runner is no exit and no boundary**: every runner control was admitted, the env prefix included; the reading holds only unsandboxed (the closed-world check refuses `--sandbox`, the scan refuses the sandbox keys), and `agy` records no sandbox per tool call for the engine to check.
4. **The denial record is in the operator's home and the session can write it**: a session that rewrites or deletes its transcript can hide a denial (a deleted one blocks the run, ADR-24); likewise the CLI log the version is read from. A subagent's denial is not read until a binding is measured.
5. **A session can write outside the working copy**, ToolkitRoot included; the orchestrator's sha256 manifest of the install (ADR-2) is what notices, as on Copilot.
6. **`AGENTS.md`, the operator's user-level MCP servers, skills and agents load** in every session (ADR-28).
7. **`rules_reload: unknown`**: whether `agy` re-reads the run-dir settings file mid-session is unmeasured; the engine rewrites it before every launch and resume.
8. **`git -C` spellings and the omitted allows** (`git push`, `git branch`, `git -C`) are as on Codex and Copilot; the push goes through the runner.
9. **A refusal worded outside `match` reads as no denial** (ADR-24), as on Copilot (ADR-21): the patterns are the 1.4.12 and 1.5.27 wordings, and a new `agy` that rewords its refusal is read as a run with no denial until the block's `match` follows it.

## Testing (stage 3)

- **Unit:** the loader's `settings` form and its refusals (the two render keys paired both ways; `config_isolation` still legal on `flags`), the per-key form table (every stage-1 and stage-2 refusal still raised), the bounded `bypass_config_dirs` form, `denial_transcript`, `output.status`, the widened `denial_continues`, the no-exact-form refusals; `session_record`'s `log-lines` form, each refusal and each `version-unconfirmed` cause, over fixtures written with the glog header, and a launch log older than a resume never satisfying the resume; `denial_record` over the committed fixture and over built transcripts for each binding failure (link, outside the root, stale, cut, no prompt record, incomplete, an `ERROR` that is no denial), and its imports held to the standard library with no `harness_probe` (BR-13); `exec_verify` for both ADR-26 readings, each with must-not-fire cases (a `flags` block with `boundary: none` still disagrees), and Copilot's and Codex's committed verdicts unchanged.
- **Through the real entry point (LESSON-946):** the settings document reaching the argv only through `{settings}`; the transcript read deciding a launch's and a close-out resume's outcome through `sprint_exec`; the version pin through the engine's launch.
- **Shipped block:** `test_harness_antigravity_exec.py` holds the launch and resume argv to a snapshot, the census golden fresh, `exec_verify` `verified` on the committed `antigravity.json` with the shipped block, the bypass scan, the surfaces, and the live script calling what the engine has.
- **End to end, offline:** the approval-protocol suite with `antigravity` as a parameter, approve and reject paths.
- **Real run:** ADR-30, run by the orchestrator, committed with its script and captures.
- **Shells and lints:** as stages 1 and 2; `exec-no-bypass` clean with `agy` in the union.
