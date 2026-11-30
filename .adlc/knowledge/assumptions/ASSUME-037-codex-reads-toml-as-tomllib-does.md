---
id: ASSUME-037
title: "Codex reads a valid config.toml the way tomllib does, and a config it cannot parse relaxes nothing"
status: unresolved
req: REQ-721
created: 2026-11-30
resolved:
---

## Assumption

Two things REQ-721's security argument stands on. For a file that is valid TOML 1.0, Codex
yields the same tables, keys and values that Python's `tomllib` does. And a `config.toml`
Codex cannot parse does not relax approval or sandboxing: Codex stops, or runs on defaults
with the sandbox the engine's argv pins. Under both, the engine's reader may refuse more than
Codex does, but a file it reads is read the way Codex reads it.

## Context

The exec engine's bypass scan and trust grant read the operator's Codex `config.toml` through
`tools/adlc/toml_merge.py`, a standard-library reader. REQ-721 holds that reader to `tomllib`
(a recorded corpus, a differential test and a seeded fuzz) because the engine cannot run
Codex's own parser. `tomllib` is the stand-in for it; nothing in the suite compares either
with Codex.

## Resolution

Not validated. REQ-721's AC-23 asks for one live Codex run against a config holding the
constructs the reader now follows, and it is owed: on 2026-11-27 the owner chose to ship
without it, the Codex plan being exhausted until 2026-11-30 and a real launch needing the
owner's yes. What was measured is the reader against `tomllib` only (`cd81fbb`: every corpus
case, 4,000 seeded configs in the suite, and several hundred thousand in one-off runs, with no
config the reader reads that `tomllib` rejects or reads differently, outside faults inside a
value the reader does not interpret).

To resolve it: run the engine's Codex launch once against a user config with a multi-line
array, a multi-line basic string and a multi-line literal string, and once against a config
Codex cannot parse, and record what Codex does. If Codex reads a valid file differently from
`tomllib`, or runs relaxed on a file it cannot parse, the reader's rules go back to a
requirement.
