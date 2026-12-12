---
id: LESSON-957
title: "A provider request tested only against canned replies can be one the configured model rejects: check the request shape against that model before deploy, and keep a model-tied feature out of a config-only model switch"
component: "adlc/space"
domain: "adlc"
stack: ["javascript", "anthropic-api"]
concerns: ["testing", "correctness", "release-gates"]
tags: ["mocked-api", "canned-response", "tool-choice", "structured-outputs", "model-config", "live-check", "hugging-face-space"]
req: BUG-329
created: 2026-12-12
updated: 2026-12-12
kind: domain
evidence: "BUG-329: the v6.0.1 Space (REQ-670) sent tool_choice {type: 'tool', name: 'record_intake'} to claude-sonnet-5-5, and the RELEASING.md live check on 2026-12-12 got HTTP 400 'tool_choice: type \"tool\" and \"any\" are not supported for this model.' Its 54 tests all answered through a mock fetch with canned tool_use replies and passed. space/tests/intake.test.js 'BUG-329: the request asks for structured output, never a forced tool call' failed on the unfixed tree (actual { type: 'tool', name: 'record_intake' }) and passes after 3cbfb53; the same live check on the v6.0.2 redeploy (Space commit ad1bf52) returned every template section and a classified gap list."
confidence: high
enforcement: "test:space/tests/intake.test.js"
generalizes: []
supersedes: []
---

## What Happened

REQ-670's Space built its Messages request around a forced tool call, the usual way to get schema-shaped output, and named its model in `space/config.json` so that changing the model would be a config edit (BR-9). Every test answered through a mock `fetch` with a canned `tool_use` reply, so the suite checked the code against the author's picture of the API. The configured model, `claude-sonnet-5-5`, rejects a forced `tool_choice`. The first real request was the post-deploy live check, after the Space was public, and every run failed before the model ran.

## Lesson

A mocked provider proves the code handles the replies you wrote, not that the provider accepts the request. When code calls a model API:

- Check each request feature against the configured model's documented support before the first deploy: forced `tool_choice`, prefill, sampling parameters, thinking settings and output formats differ by model and are where new models break old requests.
- Pin the request shape in a test written from the provider's documentation for that model (here: `output_config.format` with a JSON schema whose objects set `additionalProperties: false`, and the reply as JSON in a text block that may follow a thinking block), so a reviewer can compare test and docs.
- When the model is a config value, prefer the request shape the most models accept. A feature that only some models support turns a "config-only" model change into a code change.
- Treat the live run with a real key as the test the suite cannot be, and run it before a link goes out.

## Why It Matters

The suite was green, the build check was green, and the Space was public with a link-ready address while it could not do the one thing it exists for. A fix then costs a bug, a patch release and a redeploy.

## Applies When

Code builds requests for a model API (Anthropic, OpenAI-compatible or any other) and its tests stub the network, especially when the model id is configuration, when the code was written against an older model, or when the first real call happens only after deploy.
