---
id: TASK-383
title: "The workflow engine builds the same digest and puts each member's block in its review prompt"
status: complete
parent: REQ-744
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-385]
repo: adlc-toolkit
---

## Description

Bring `/sprint --workflow` to parity (BR-9): `verify()` runs a digest IO leaf per
touched repo, a Haiku surfaces explorer and a second IO leaf that applies the
surfaces, renders every member's block and records `verify.panel`. `reviewPrompt`
puts the member's block in its prompt. Step D's re-check prompts carry none.

## Files to Create/Modify

- `workflows/adlc-sprint.workflow.js` — `DIGEST`/`SURFACES` schemas, `digestBuildPrompt`, `surfacesPrompt`, `digestApplyPrompt`, `digestBlockFor`, `reviewPrompt` gains a `digestBlock` argument
- `workflows/tests/helpers.test.js` — the new pure helpers and prompts
- `workflows/README.md` — the digest leaves

## Acceptance Criteria

- [ ] `reviewPrompt` with a block puts it in the prompt for all six members; without one the prompt is unchanged from today.
- [ ] `digestBlockFor` returns no block when the digest result failed or lacks the member.
- [ ] The digest prompts name `diff_digest.py` `build`, `surfaces`, `slices`, `render` and `panel --state`, and the failed path `panel --failed`.
- [ ] `node --test 'workflows/tests/*.test.js'` passes.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-9 | test-case | `workflows/tests/helpers.test.js::REQ-744 reviewPrompt carries the digest block` | no |
| BR-2 | test-case | `workflows/tests/helpers.test.js::REQ-744 digestBlockFor gives each member its own block` | no |
| AC-2 | test-case | `workflows/tests/helpers.test.js::REQ-744 reviewPrompt carries the digest block` | no |
| BR-1 | test-case | `workflows/tests/helpers.test.js::REQ-744 a failed digest gives no block` | yes |

## Technical Notes

- The script has no filesystem access: the IO leaves run the fences and return schema objects.
- Leaf models: the IO and explorer leaves pass `model: 'haiku'`.
- Keep `panelMembers()` six; the explorer is not a panel member.
