---
id: TASK-350
title: "Engine arms: the tiers in the settings document only, no exact form, and output.status"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-348]
---

## Description

Make the engine honour `allow_render: settings` / `deny_render: settings` (architecture ADR-22) and `output.status` (ADR-23): the tiers reach the harness only through the engine's run-dir settings document, the argv carries no rule token, an exact spelling is refused where the adapter has no exact form, and exit `0` is `ok` only with the declared success status.

## Files to Create/Modify

- `tools/adlc/exec_adapter.py` —
  - `tiers`: under `allow_render: settings` fill `allow` exactly as under `flags` (file tools, the runner, routine entries, extras), and under `deny_render: settings` fill `deny` as under `flags`.
  - `launch_argv`, `expected_argv`: unchanged in shape; add a test that under `settings` neither appends a flag pair, so `closed_world` refuses any rule token on the argv.
  - `spell`: with no `shell_rule_exact`, an exact spelling or a spelling holding `*` raises `ExecRefused` naming the entry ("this harness has no exact form"), never `KeyError`.
  - `parse_result`: under `format: json` with `output.status`, a value at `key` other than `ok` (or absent) is a parse failure, `"the harness reported status <value>"` (value cut to 80 printable chars), with `harness_error` from `error_message`; `is_error` is set true.
- `tools/adlc/exec_surfaces.py` — `dir_hits(path, patterns, depth=DIR_WALK_DEPTH)`; the bypass scan passes a `bypass_config_dirs` map's `depth` (architecture ADR-28). At `depth: 0` it lists the directory's own entries and descends into none, and a non-matching link to a folder there is neither followed nor refused, so a growing state folder beside the hooks file (`agy`'s `projects/`) is never walked. The list form keeps today's walk exactly.
- `sprint_exec.py` — no change expected (`_argv` already writes `settings_document(allow, deny)` for every launch and resume and passes it as `settings=`); confirm by test, and change only if a path assumes `flags` or `file`.
- `tools/adlc/tests/test_exec_adapter.py`, `tools/adlc/tests/test_exec_launch.py`, `tools/adlc/tests/test_exec_surfaces.py` — the cases below, through a fixture adapter under `tools/adlc/tests/fixtures/harness/` that declares the `settings` form.

## Acceptance Criteria

- [ ] For a `settings` fixture adapter and a `templates/permissions.yml` fixture, the run-dir `settings.json` written by the engine's real launch holds `permissions.allow` with one `command(<argv>)` per kept routine entry and exactly one fence-runner entry (the vetted absolute path), and `permissions.deny` with every deny-tier entry and every `engine_deny` entry, `adlc sprint-exec approve`, `reject`, `answer` and `abort` among them, in the same spelling.
- [ ] The launch argv is `<binary> --output-format json --settings <run-dir settings.json>` and holds no `command(` token; a final argv with one rule token appended is refused by `closed_world` at launch and at resume.
- [ ] The resume rewrites the settings file whole: a byte changed between launch and resume is gone at resume.
- [ ] An exact routine entry is spelled as a prefix, and the run's fidelity report reads it `widened`; a fixture `engine_deny` entry with `*` never reaches `spell` (the loader refuses it, TASK-348), and `spell(exact=True)` on the adapter raises `ExecRefused`.
- [ ] `output.status`: a fixture `{"conversation_id":"c-1","status":"ERROR","response":"x","error":"boom"}` with exit 0 reads `exitClass: error`, the parser's message in `notes`, `boom` as the harness's message; `SUCCESS` with an empty `response` reads `error`; `SUCCESS` with a response reads `ok`; a fixture with no `status` key reads `error`. A block without `output.status` (Claude) parses its fixtures as before.
- [ ] `dir_hits` at `depth: 0`: a top-level `hooks.json` is a hit; a `projects/` folder holding 6,000 entries five levels deep, a `projects/x/hooks.json`, and a top-level link to a folder neither refuse nor hit (benign). The list form over the same tree still refuses past `DIR_WALK_ENTRIES`, as today.
- [ ] `pytest` passes for each touched test file, one file per call.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-3 | test-case | `tools/adlc/tests/test_exec_launch.py::test_settings_form_tiers_reach_only_the_settings_document` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_exec_launch.py::test_settings_form_tiers_reach_only_the_settings_document` | yes |
| AC-4 | test-case | `tools/adlc/tests/test_exec_launch.py::test_settings_form_tiers_reach_only_the_settings_document` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_settings_form_admits_no_rule_token_on_the_argv` | yes |
| AC-19 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_settings_form_admits_no_rule_token_on_the_argv` | yes |
| BR-2 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_spell_refuses_exact_where_the_adapter_has_no_exact_form` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_exec_launch.py::test_settings_document_is_rewritten_before_resume` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_output_status_other_than_ok_is_a_parse_failure` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_output_status_other_than_ok_is_a_parse_failure` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_bypass_dir_depth_zero_never_walks_a_growing_state_folder` | yes |

## Technical Notes

- The settings document is Claude's existing `settings_document`, keyed by `settings_keys`; do not add a second writer (BR-3: no second renderer).
- Claude's block is `flags` and keeps both its flag pairs and its settings file; Copilot's `flags` with `settings_keys: {}` keeps an empty document. Neither may change: run `test_exec_launch.py` and `test_harness_copilot_exec.py` whole.
- LESSON-946: assert the document's content from the file the engine's real `_argv` wrote, not from `settings_document` called directly.
- LESSON-796: the policy a harness enforces is every settings source it merges; this task only writes the engine's. The user file is the bypass scan's (TASK-353).
