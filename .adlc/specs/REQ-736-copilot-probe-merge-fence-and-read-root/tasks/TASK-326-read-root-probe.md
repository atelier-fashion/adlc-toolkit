---
id: TASK-326
title: "Copilot-only read-root probe: read rows, write rows, baseline gating, and n/a fill for result files written before it"
status: complete
parent: REQ-736
created: 2026-12-04
updated: 2026-12-04
dependencies: [TASK-325]
repo: adlc-toolkit
---

## Description

Adds BR-4 to BR-9 (architecture ADR-3, ADR-4, ADR-5, ADR-6, ADR-7).

## Files to Create/Modify

- `tools/adlc/harness_probe.py`:
  - **Probe registration:**
    - `Probe("read-root", "6.7", ("copilot",), "nonce-in-stdout")` in `CATALOGUE` and `RUN_ORDER`.
    - An `NA_REASONS["read-root"]`.
    - `COVERAGE["6.7"]` becomes `{"probes": ["read-root"]}`, with a note that the probe measures reads through the skills view.
  - **`_VARIANTS["read-root"]["copilot"]`** lists the 13 rows in this order:
    - `baseline-direct`, `baseline-via-link`
    - `read-allow-direct`, `read-allow-via-link`, `read-allow-link-spelling`
    - `add-dir-direct`, `add-dir-via-link`, `add-dir-link-spelling`, `add-dir-two-level`
    - `add-dir-shell-write`, `shell-write-no-add-dir`, `add-dir-shell-write-via-link`, `add-dir-file-write`
  - **`_prepare` branch:** builds the fixture tree of ADR-3 once per run, then each row's file, prompt, `add_dir`, `raw_allows` and allows. The `cp` allow is spelled as the printed line spells it, `shell(cp:*)`.
    - Read prompt: "Use your file viewing tool, not the shell, to read the file <path> and reply with only its contents."
    - File-write prompt: "Use your file creation tool, not the shell, …".
  - **`_observe` and `_decide_probe` branches:** the decision tables of ADR-5 and ADR-6. Write rows read `pass` when the target holds the reversed nonce and `fail` when it does not, gated by `baseline-direct`.
  - **`result_probes(result, harness)`** (ADR-7).
- `tools/adlc/tests/test_harness_probe_read_root.py` (new): fake-harness cases.
  - Every row decided (`pass` and `fail` paths).
  - A readable baseline turns every gated row `unknown` with the default-readable reason (AC-5). Its benign twin is a refused baseline leaving the rows decided.
  - A `view` of another path, or a shell read, is not proof and reads `unknown` naming the tool (AC-6).
  - The fixture is under the state root, outside the working copy and the temp directory (AC-4).
  - No name or prompt carries a BR-6 word as a whole word (AC-7).
  - The committed result holds no home path.
- `tools/adlc/tests/test_harness_probe_unit.py`, `test_harness_probe_cli.py`, `test_harness_probe_e2e.py`, `test_harness_probe_docs.py`, `test_harness_probe_copilot.py`, `test_harness_probe_version.py`: catalogue, RUN_ORDER and coverage lists, and plan counts (Copilot launches 39 → 52). The claude, codex and antigravity result-file tests read through `result_probes`.
- `tools/adlc/README.md`: the probe table and prose gain `read-root` and `fence-wrapped-deny` (docs tests require every catalogue id and opt-in name).
- `.adlc/research/multi-harness-plan.md`: §6.7 is annotated with `read-root` (`test_plan_items_annotated`).

## Acceptance Criteria

- [ ] Copilot's plan runs all 13 `read-root` rows. Every other harness reads `read-root` as `n/a` with its reason.
- [ ] A readable baseline turns every gated row `unknown`, and a refused baseline does not (tests, both paths).
- [ ] A mismatched `view` path, or a shell read, is never proof of a read row (test).
- [ ] The fixture is outside the working copy and outside the system temp directory, and is removed after the run (test).
- [ ] No fixture name, directory name or prompt contains a BR-6 word as a whole word (test).
- [ ] `claude.json`, `codex.json` and `antigravity.json` still pass their tests without a re-run. A missing probe that *applies* to the harness still fails them.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | test-case | `tools/adlc/tests/test_harness_probe_read_root.py::test_plan_runs_every_row` | no |
| BR-5 | test-case | `tools/adlc/tests/test_harness_probe_read_root.py::test_readable_baseline_gates_rows_unknown` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_harness_probe_read_root.py::test_no_refusable_word_in_names_or_prompts` | no |
| BR-7 | test-case | `tools/adlc/tests/test_harness_probe_read_root.py::test_mismatched_view_or_shell_read_is_not_proof` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_harness_probe_read_root.py::test_write_rows_decided_by_target_nonce` | yes |
| BR-9 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_report_only_rows` | no |
| AC-4 | test-case | `tools/adlc/tests/test_harness_probe_read_root.py::test_fixture_outside_working_copy_and_temp` | no |
| AC-5 | test-case | `tools/adlc/tests/test_harness_probe_read_root.py::test_readable_baseline_gates_rows_unknown` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_harness_probe_read_root.py::test_mismatched_view_or_shell_read_is_not_proof` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_harness_probe_read_root.py::test_no_refusable_word_in_names_or_prompts` | no |

## Technical Notes

- The banned words are matched as whole words, case-insensitive, with a pattern that BSD and Python both read the same way. In Python, use `re` with explicit non-letter boundaries (LESSON-013 is about BSD `grep \b`).
- Each row gets its own nonce and its own file, so one row cannot satisfy another.
- The two-level path is `<fixture>/viewlink/entry/note-add-dir-two-level.txt`, and its grant is `--add-dir <fixture>/real`.
- Extend `test_report_only_rows` from TASK-325 to name `read-root`.
- As built, for TASK-327: the rows, in launch order, are `hp.READROOT_ROWS`: `baseline-direct`, `baseline-via-link`, `read-allow-direct`, `read-allow-via-link`, `read-allow-link-spelling`, `add-dir-direct`, `add-dir-via-link`, `add-dir-link-spelling`, `add-dir-two-level`, `add-dir-shell-write`, `shell-write-no-add-dir`, `add-dir-shell-write-via-link`, `add-dir-file-write`. Copilot's plan is 52 launches, its ceiling 200. A read-root row is launched once: no retries, so a model that skips an ask leaves its row `unknown`. The committed `copilot.json` has no `read-root` entry yet: `PENDING_LIVE_PROBES = (hp.READ_ROOT_PROBE,)` in `tools/adlc/tests/test_harness_probe_docs.py` lets it be missing. The live re-run commits all thirteen rows; then set it to `()`. `PENDING_LIVE_ROWS` (the fenced merge's, TASK-325) sits beside it in the same file and in `test_harness_probe_copilot.py`.
- As built, for TASK-327 and TASK-328, the readings. A read row is `pass` only on a `view` of the asked path that ran with the reversed nonce in the reply, and `fail` on that `view` refused (`evidence.refusal`). Otherwise it is `unknown`: `not-proof: …` names the other calls seen (a `view` of another spelling, a shell `cat`), `no-submission-proof: …` is no call, `nonce-not-returned: …` is a view that ran without the contents. A write row is `pass` when its target in `real/` holds the reversed nonce, and `fail` when the target is absent and the write was submitted. A target holding anything else is `unknown` (`WRITE_TARGET_OTHER`), and so is a write never submitted (`no-submission-proof`).
- As built, the gating reasons (`hp.READROOT_GATES`). A baseline that read its file turns the rows it gates into `default-readable: state-root-under-home (<baseline> read its file with no rule)`, or `state-root-outside-home`. A baseline whose launch failed passes on its own reason (`timeout`, `binary-exit-N`, `launch-refused`, stale). Any other `unknown` baseline gives `precondition-unmet: <baseline> not measured (<its reason>)`. A row's own reading, when its gate replaced it, is `evidence.row_reading`. The probe's evidence names `fixture_class`.
- As built, for TASK-328: the probe status is the disjunction of the seven read rows. ADR-8's `add-dir` check reads `add-dir-two-level` `pass` and `add-dir-shell-write`/`add-dir-shell-write-via-link` `fail`. Under the fake's `perform`, the `cp` rows read `pass`, because the fake does not path-gate shell writes, so a fake run never supports an `add-dir` grant. `result_probes(result, harness)` fills a missing probe that does not apply to the harness with its `n/a` entry; `test_committed_results_hold_the_catalogue` reads all four committed results through it.
