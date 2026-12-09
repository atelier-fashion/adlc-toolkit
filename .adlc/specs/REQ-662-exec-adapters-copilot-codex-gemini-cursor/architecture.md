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
