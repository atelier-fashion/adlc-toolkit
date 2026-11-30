---
id: ASSUME-036
title: "The kernel reports the connecting process's pid on the exec supervisor's AF_UNIX socket, for every client a supported launch runs"
status: unresolved
req: REQ-720
created: 2026-11-30
resolved:
---

## Assumption

`LOCAL_PEERPID` on macOS and `SO_PEERCRED` on Linux report the pid of a live client of an
`AF_UNIX` stream socket, and that pid is the client's own, for every client a supported launch
runs: from a plain shell, and as a separate command of each shipped harness's `/sprint` skill
channel. REQ-720 BR-17 refuses every dispatched operation but `ping` when the read fails or
reports 0, so a supported launch that reports no pid for the operator's own client would refuse
the operator's `approve`.

## Context

REQ-720 made the exec supervisor trust only the kernel's peer pid (BR-16, BR-17) and refuse to
start when it cannot read its own (BR-18). The spec left the measurement to `/architect`.
Linux reports 0 for a peer outside the supervisor's pid namespace, which BR-18's self-check
cannot see, so a supervisor in a sandbox with its own pid namespace would refuse every client
outside it.

## Resolution

Partly validated on 2026-11-27, on macOS 27.2 with Python 3.9.6
(`.adlc/specs/REQ-720-exec-answer-token/architecture.md`, "Measurements the spec asked for"):
the kernel's pid equalled the client's for a direct child, a backgrounded subshell, an
`sh -c` child, and a client started by a separate command of a Claude Code session, and the
self-connect read the supervisor's own pid. Every test of the merged suite (`8be1d5c`) that
sends a request over a real socket passed on the same host.

Not run: Linux, and any Codex launch. To resolve it, run
`tools/adlc/tests/test_req720_answer_token.py` on a Linux host, and connect a client from a
Codex `/sprint` session to a supervisor started the same way. If either reports 0 or no pid,
BR-17 and BR-18 go back to a requirement before that launch is supported.
