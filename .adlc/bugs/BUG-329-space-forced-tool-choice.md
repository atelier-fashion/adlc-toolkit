---
id: BUG-329
title: "The Hugging Face Space fails every live run: claude-sonnet-5-5 rejects its forced tool_choice"
status: resolved
severity: high
created: 2026-12-12
updated: 2026-12-12
component: "space/intake"
domain: "space"
stack: ["javascript", "anthropic-api"]
concerns: ["launch", "structured-output"]
tags: [space, hugging-face, intake, tool-choice, structured-outputs, error-classes, follow-up-6.0.1]
introduced_by: [REQ-670]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

During RELEASING.md's live check of the v6.0.1 Space (huggingface.co/spaces/luelling/adlc-spec-intake, 2026-12-12), every run with a real key failed with:

`Unclassified error: HTTP 400 — tool_choice: type "tool" and "any" are not supported for this model.`

The model is `claude-sonnet-5-5`, from `space/config.json`. The page's sample run, which needs no key, worked.

A first attempt, with an Anthropic key created outside any workspace, failed earlier with `Unclassified error: HTTP 400 — This API key is not scoped to a workspace, so this request must include the anthropic-workspace-id header …`. The page labelled it unclassified and repeated advice the visitor cannot act on (add a header).

## Reproduction

1. Open the Space, paste a workspace-scoped Anthropic API key and the sample transcript from `space/sample.js`.
2. Click **Draft the requirement**.
3. The request returns HTTP 400 and the page shows the unclassified error above.

## Expected Behavior

The run returns a draft requirement with every template section and a gap list. A key that is not scoped to a workspace is reported as a key problem, with a step the visitor can take.

## Actual Behavior

Every live run fails before the model runs. The Space cannot do the one thing it exists for.

## Environment

- Space deployed from tag v6.0.1, commit ffa338d on the Space repo.
- Model `claude-sonnet-5-5`, anthropic-version `2023-06-01`.

## Root Cause

Prior lessons consulted:
- LESSON-908 — A regex copied from sed or grep into Python or JavaScript keeps its text and loses its cost (score 1)
- LESSON-735 — A sed regex ported to JavaScript must keep sed's matching rules, not just its syntax (score 1)
- LESSON-736 — An ES-module 'run when invoked directly' guard that compares path strings silently does nothing under a symlinked path (score 1)
- LESSON-712 — A rule phrased 'whoever performs X owns Y' reaches only the sites you edit (score 1)
- LESSON-331 — Closed output schemas silently rot when a new code path adds payload fields (score 1)

None describes a request shape the target model rejects.

REQ-670 ADR-4 chose "one forced tool call returns structured output": `buildRequest` in `space/intake.js` sent `tools: [record_intake]` with `tool_choice: { type: "tool", name: "record_intake" }`, and `parseResult` read the `tool_use` block's input. `claude-sonnet-5-5`, the model `space/config.json` names, rejects a forced `tool_choice` of type `tool` or `any` with HTTP 400, so the request failed before the model ran. The same choice contradicts REQ-670 BR-9: changing the model was meant to be a configuration change, but the request shape only works on models that still accept forced tool use.

Every Space test answers with a canned `tool_use` reply through a mock `fetch`, so the suite checked the code against its own assumption about the API and passed. The first request to the real API was the RELEASING.md live check, after the Space was public.

The workspace error is separate. `classifyError` matched four classes positively (BR-10) and left everything else `unclassified`, which is right, but the 400 for a key created outside any workspace is a key problem with a recognisable message, and the page passed on the API's advice to add a header, which a visitor cannot do.

Attribution: `git blame` of `buildRequest` (space/intake.js 186–203) and `classifyError` (367–376) on 6bec22d reaches REQ-670 only.

## Resolution

- `buildRequest` sends `output_config: { format: { type: "json_schema", schema } }` with the schema the tool used to carry, now with `additionalProperties: false` on both objects (structured output requires it), and no `tools` or `tool_choice`. The system prompt asks for the JSON object instead of naming a tool.
- `parseResult` reads the first `text` block, which comes after any `thinking` block, and parses it as JSON. Text that is not JSON is an unclassified error saying so. The field validation after it is unchanged.
- `runIntake` reports `stop_reason: "refusal"` as an unclassified error that says the model declined, before any parse, because a refusal's output need not match the schema.
- `classifyError` maps a 400 whose message says the key is "not scoped to a workspace" to `invalid_key`, and the page replaces the API's header advice with the step a visitor can take: create a key inside a workspace. Every other 400 stays `unclassified`.
- REQ-670's ADR-4 carries a note that BUG-329 superseded it.

Four tests named `BUG-329: …` in `space/tests/intake.test.js` pin the request shape, the reply shape, the refusal and the workspace key. Run before the fix (`node --test --test-name-pattern 'BUG-329' space/tests/intake.test.js`) all four failed on assertions, the first with `claude-sonnet-5-5 rejects tool_choice tool and any` (actual `{ type: 'tool', name: 'record_intake' }`); after it, all four pass. The existing tests' canned replies moved to the structured-output shape. The real request was not exercised from here: no API key is available to this session, so the fix is confirmed only by the live check after redeploy.

## Files Changed

- `space/intake.js` — structured output in place of the forced tool call; text-block JSON parsing; refusal handling; the workspace-key class and hint.
- `space/tests/intake.test.js` — the four BUG-329 tests; the reply helper and two request assertions moved to structured output.
- `space/tests/page.test.js` — three canned replies moved to structured output.
- `.adlc/specs/REQ-670-hugging-face-space-spec-intake-demo/architecture.md` — ADR-4 marked superseded.
- `CHANGELOG.md` — Unreleased: Fixed, BUG-329.

## Deployment

- Merged as #434 (`3cbfb53`) and released in 6.0.2 (#435, `55398b6`, tag `v6.0.2`).
- Space `luelling/adlc-spec-intake` redeployed from `v6.0.2` as Space commit `ad1bf52`. Every served file matches the tag (`index.html` once Hugging Face's injected script and meta tags are removed), and the page shows `claude-sonnet-5-5` and toolkit version 6.0.2.
- Live check (RELEASING.md "The Hugging Face Space" step 4), 2026-12-12, by the maintainer with a workspace-scoped key: the sample transcript returned a result, and the downloaded `requirement.md` holds every template section and a Provenance gap table with two blocking and six assumption gaps.

## Lessons

- LESSON-957 — a provider request tested only against canned replies can be one the configured model rejects.
