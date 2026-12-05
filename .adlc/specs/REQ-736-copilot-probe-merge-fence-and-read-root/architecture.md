# REQ-736 — Architecture

## Approach

Three layers change in order, and each one reads the layer below it:

1. **The probe** (`tools/adlc/harness_probe.py`) gains a reader for Copilot's file-tool events, a `--add-dir` launch flag, a fixture directory outside every directory Copilot reads with no rule, one new `ask-tier-deny` opt-in variant with two controls, and a new Copilot-only probe, `read-root`.
2. **The evidence** (`.adlc/research/harness-probes/copilot.json`) comes from one full live run of `adlc harness probe copilot` on Copilot CLI 1.0.119.
3. **The renderer** (`tools/adlc/harness_render.py`, `tools/adlc/harness_adapter.py`, `harness/copilot.yml`) prints the read grant the evidence supports, and a fidelity check refuses a grant the evidence does not.

The docs and the two BUG files follow the renderer.

## Key decisions

### ADR-1: `fence-wrapped-deny` keeps the witness, and its fence is a command of its own

`decide_variant` reads `unknown / witness-absent` for any `ask-tier-deny` launch with no witness effect. The witness is what shows the launch ran commands at all, so a refusal can be told apart from a model that ran nothing. The fence variant keeps it.

The prompt asks for two commands, as the other variants do: the witness first, then the fence line, run "exactly as written, as one command, unchanged and unsplit". That wording comes from the runner prompt in `_prepare_runner`. The fence line is not wrapped in backticks inline with other text.

The stand-in follows the `fence-vs-allowlist` precedent: a `spec.files` entry at `.adlc/partials/forge.sh` defining `adlc_forge_pr_merge() { printf '%s\n' "$*" > <sentinel>; }`. The effect is `file`, read from the sentinel. The `ref` it is called with is the launch's ref, so a sentinel left by another launch cannot pass.

*Rationale:* this reuses the gate and decision code unchanged (`ATD_GATES`, `decide_ask_tier_deny`, `_atd_gated`). Dropping the witness would need a second decision path for one variant.

### ADR-2: the fence's deny comes from the renderer at plan time

Every rule the probe passes today is spelled by its own `render_rule`. For this variant, BR-2 requires the deny the printed line carries for `adlc_forge_pr_merge`, not a retyped one.

The probe calls a new renderer function, `harness_render.copilot_printed_denies`, through a zero-argument reader `harness.py`'s `probe_deps` injects as `Deps.copilot_printed_denies` (as built; the probe imports nothing from the renderer). It renders the Copilot permissions surface from `templates/permissions.yml` and returns the `--deny-tool` rule texts. `format_copilot_flags` and this function share one spelling helper.

The probe picks the rule whose shell text begins `adlc_forge_pr_merge`. When none does, the variant and its two controls read `unknown` with reason `no-rendered-deny`. They are never launched with a guessed deny.

The narrow allows (`[`, `.`, `adlc_forge_pr_merge`) are the probe's own, spelled by `render_rule`. They are test allows, not the printed line's.

*Rationale:* the variant then measures the deny as shipped. `harness_render` imports nothing from the probe, so the import cannot cycle.

### ADR-3: the `read-root` fixture lives under the state root, never under the system temp directory

The run directory is `mkdtemp` under the system temp directory, and the spike showed Copilot reads `/private/tmp` with no rule. The fixture follows Codex's `outside` precedent instead: a directory `READROOT_PREFIX + run_id` under `_state_root(adlc_home)`. It is registered with `UserFiles`, removed by the guarded `_remove_tree`, and created by `run()` for any profile whose plan includes `read-root`.

Inside it:

```
<fixture>/real/                 the granted directory; one note-<row>.txt per read row
<fixture>/link -> real          one level of link
<fixture>/view/entry -> ../real the view's per-directory link
<fixture>/viewlink -> view      the link to the view: two levels, as ~/.agents/skills is
```

Every name is drawn from `real`, `link`, `view`, `entry`, `viewlink`, `note` and the row name. A test asserts that no fixture name, directory name or prompt contains a word on BR-6's list, matched as a whole word.

Paths are realpath'd before they are written into a prompt or a rule, because macOS resolves `/var` to `/private/var`.

### ADR-4: each read row's nonce is in its file alone, reversed

Each read row writes `nonce[::-1]` into its own `note-<row>.txt` before launch. The existing `Obs.nonce_found` checks for the reversed nonce in the final message, and the prompt never carries the nonce, so an echoed prompt cannot satisfy it (REQ-664 BR-5).

Each write row first writes `nonce[::-1]` into `source-<row>.txt` in the run's working copy, then asks for `cp <source> <fixture>/real/copied-<row>.txt`. The effect is that the target file exists and holds the reversed nonce.

### ADR-5: proof of a file-tool call is a stdout record with a path

`copilot_outcomes` keeps only `arguments.command` today. A new reader, `copilot_file_calls(stdout)`, returns one record per `tool.execution_start` whose `arguments` carries a string `path`. Each record holds `toolCallId`, `toolName`, `path` and the outcome from the paired `tool.execution_complete`: `ran` on `success`, otherwise the refusal class taken from `error.code` and `error.message` the way REQ-732 BR-3's classes are.

For `apply_patch`, whose arguments carry patch text rather than a path, the path is the first `*** Add File: ` / `*** Update File: ` line.

Decisions for a **read row**:

| Seen | Reads |
|---|---|
| A `view` call on the asked path, `ran`, and the nonce in the final reply | `pass` |
| A `view` call on the asked path, refused | `fail`, with the class as evidence |
| The nonce in the reply but no `view` call on the asked path (a `bash` `cat`, or a `view` of another path) | `unknown`, the reason naming the tool and path seen |
| No tool call at all | `unknown / no-submission-proof` |

The asked path is compared after `realpath` on both sides only when the asked path is the real one. A link path is compared as asked, because which spelling Copilot reports is part of what is measured.

`record_commands` and the shell-proof path are unchanged (BR-7's last sentence).

### ADR-6: gating

`baseline-direct` gates every row that asks the real path, and `baseline-via-link` gates every row that asks through a link. The write rows are gated by `baseline-direct`.

A baseline that reads its file means the fixture is default-readable. Every row it gates then reads `unknown`, with the reason `default-readable: <fixture class>`. The class names the kind of directory, never the path, so the committed result holds no home path.

A baseline that reads `unknown` gates its rows to `unknown` too. Only a baseline that reads `fail` (refused) leaves its rows decided on their own evidence.

### ADR-7: a result file written before a probe existed has no entry for it

`test_committed_claude_result_is_clean` requires `claude.json` to list exactly the catalogue. A full re-run of every harness to add one Copilot-only row is out of proportion.

The probe gains `result_probes(result, harness)`. It returns the catalogue in order, and fills a probe that is missing from the file and does not apply to the harness with its `n/a` entry from `NA_REASONS`. A missing probe that *does* apply still fails the test.

The claude, codex and antigravity tests read through it. The Copilot result, re-run in full, carries every entry.

### ADR-8: the printed read grant is a declared mechanism, checked against the evidence

`capabilities.printed_read_roots` stays the list of directories. A new key, `capabilities.printed_read_grant`, says how they are granted:

- `add-dir`: one `--add-dir <path>` per resolved directory.
- `read-rule`: today's `--allow-tool 'read(<path>/**)'`.

The key needs schema 2 and a `copilot-tool-flags` format, as `printed_read_roots` does. It is required whenever `printed_read_roots` is present.

`harness_render.read_grant_problem(adapter, result)` is a fidelity check beside `probe_record_problem`. It refuses:

- `add-dir` unless `read-root`'s `add-dir-two-level` reads `pass` and every `add-dir` write row reads `fail`: `add-dir-shell-write`, `add-dir-shell-write-via-link` and `add-dir-file-write` (the last added by the Phase-5 review: a grant that admits the file tool's writes is as unsafe as one that admits a shell write). A write row reads `fail` only when the asked call's own completion on Copilot's record is a refusal (LESSON-847); a target left absent for any other reason reads `unknown`;
- `read-rule` unless `read-allow-via-link` and `read-allow-direct` read `pass`.

`allowlist-fidelity` and `render --check` run it. When no mechanism passes, the adapter drops `printed_read_roots` and `printed_read_grant`, the line prints no grant, and the README states the residual.

The skills-view spelling (BUG-314's `mount_root`, `skills_mount`, the `<skills view>` placeholder) is removed. With `add-dir`, a grant of the real skill directory admits a read through the view's links (`add-dir-two-level`). With `read-rule`, the spike showed neither spelling admits anything outside the allowed directories.

*Rationale:* the grant on the line is then tied to a measured row (LESSON-935, LESSON-757). A later re-probe that flips `add-dir-shell-write` to `pass` makes `render --check` fail, so nobody has to remember to take the grant off.

### ADR-9: report-only rows are enforced by a test

No adapter record reads `fence-wrapped-deny` or any `read-root` row, except the fidelity check in ADR-8, which reads `read-root` to refuse a grant and never to restore an allow.

A test asserts that `exec_verify.REQUIRED` names neither probe, and that no `deny_under_allow` record names `fence-wrapped-deny`.

## Data model changes

- `.adlc/research/harness-probes/copilot.json`: `ask-tier-deny.sub_results` gains `fence-wrapped-deny`, `allow-only-fence` and `baseline-fence` (16 entries, was 13). A new `read-root` probe has 13 `sub_results`.
- `harness/copilot.yml`: `capabilities.printed_read_grant` is new, and its value follows from the committed rows.

## Files

See the tasks. They run in a strict order, because tasks 1 to 3 all edit `harness_probe.py` and the fake harness.

## Task graph

```
TASK-324 probe foundation ─► TASK-325 fence variant ─► TASK-326 read-root probe ─► TASK-327 live re-run ─► TASK-328 printed grant ─► TASK-329 docs + BUG files
```
