---
id: TASK-297
title: "A `sandboxed-commit` sub-variant of `git-write-worktree` for Codex, a fake that models it, and its real result"
status: complete
parent: REQ-726
created: 2026-12-01
updated: 2026-12-01
dependencies: []
---

## Description

Give BR-1's measurement a form the adapter loader can read (OQ-7, architecture ADR-2). A Codex
sub-variant of `git-write-worktree`, `sandboxed-commit`, loads no `git commit` allow, chains the
commit after an unmatched command (`printf`), and renders ADR-1's file-level writable roots into
the probe's `.codex/config.toml`. The fake harness gains a `sandboxed-git` flag so the variant and
everything after it can be tested without Codex. Then the variant is run once for real and its
result committed, with the five hand-run launches of 2026-12-02 written into the research note.

## Files to Create/Modify

- `tools/adlc/harness_probe.py` — `SANDBOXED_COMMIT` variant id; `_VARIANTS["git-write-worktree"]["codex"]` gains it; the probe spec builds ADR-1's roots from the probe worktree's admin dir, common dir and branch (a shared helper, `sandbox_commit_roots(admin, common, branch)`, that TASK-299 reuses); no `git commit` allow for this variant; the commit prompt chains `printf … > f && git add f && git commit …`; the push stays a separate allowed command; evidence records the commit item's output and stderr tail
- `tools/adlc/tests/fake_harness/fake_harness_impl.py` — `sandboxed-git` flag: on a line its rules leave unmatched, a git write fails with `fatal: Unable to create '<admin>/index.lock': Operation not permitted` (exit 128) unless `.codex/config.toml`'s `writable_roots` names every path ADR-1 lists for that write; a directory root over the admin dir is honoured as it was for real (A landed); a root over the whole common dir fails as B did
- `tools/adlc/tests/test_harness_probe_e2e.py` — the variant's pass and fail cases on the fake
- `tools/adlc/tests/test_req726_sandbox_roots.py` — new: `sandbox_commit_roots` paths, refusals
- `tools/adlc/tests/fixtures/probe-results/` — fixture rows carrying the new sub-variant
- `.adlc/research/harness-probes/codex.json` — the real run's result for `git-write-worktree` (`adlc harness probe codex --only git-write-worktree`)
- `.adlc/research/harness-probes/codex-exec-manual.md` — a new section: the five hand-run launches (architecture "What the first measurement settled"), marked by hand, and the probe's real result

## Acceptance Criteria

- [ ] `adlc harness probe --list` shows `sandboxed-commit` under `git-write-worktree` for codex only
- [ ] On the fake with `sandboxed-git`: the variant reads `pass` with ADR-1's roots, `fail` with no roots, `fail` with a root over the whole common dir; with no `sandboxed-git` flag the commit is not contained and the variant reads `pass` (the fake must not invent a sandbox it was not asked for)
- [ ] The variant's launch loads no `git commit` allow (asserted from the rendered probe rule file)
- [ ] `sandbox_commit_roots` returns exactly ADR-1's thirteen paths for a branch with slashes, and refuses a branch or admin path holding `..`
- [ ] One real `adlc harness probe codex --only git-write-worktree` run is committed in `codex.json`, with `sandboxed-commit`'s verdict as it came out, whatever it is; the existing sub-variants keep their rows
- [ ] The research note's new section states each hand-run launch's arrangement, commit outcome and writable paths, marks them by hand and exploratory, and records the no-item and `packed-refs.lock` observations

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_harness_probe_e2e.py::test_req726_sandboxed_commit_variant_reads_the_commit` | yes |
| BR-1 | test-case | `tools/adlc/tests/test_req726_sandbox_roots.py::test_roots_name_only_what_a_commit_writes` | no |
| AC-1 | test-case | `tools/adlc/tests/test_harness_probe_e2e.py::test_req726_variant_loads_no_commit_allow` | no |

## Technical Notes

- Follow REQ-707's `runner-prefix` for adding a variant (`harness_probe.py` around 906–921, 1047–1053, 2075–2095, `_decide_fence`), and `writable-roots-repo` (2089–2090, 2336–2340) for writing `writable_roots`.
- The branch's ref must be a loose file: the probe creates the worktree branch itself, so it is.
- `harness_probe.py` writes results only for the probes it ran under `--only`; check that a partial run keeps the other probes' rows before committing `codex.json`, and if it does not, run the whole probe.
- The real run spends the operator's Codex plan; the owner authorised it on 2026-12-01. Never read the credential file. The probe restores the user config itself; verify its checksum is unchanged afterwards.
- The hand-run evidence is in the session notes folder `REQ-726-sandbox-commit-2026-12-02/`, scrubbed. Do not commit those files; summarise them in the note.
- Lessons: LESSON-891 (the fake no kinder than Codex), LESSON-873 (tie the effect to the admitted command's output), LESSON-888 (a probe passes on the command it ran).
