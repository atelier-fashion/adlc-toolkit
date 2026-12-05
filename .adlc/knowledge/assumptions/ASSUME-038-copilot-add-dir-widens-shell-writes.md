---
id: ASSUME-038
title: "Copilot's --add-dir widens where an allowed shell command may write, not only what the file tools may read"
status: validated
req: REQ-736
created: 2026-12-04
resolved: 2026-12-04
---

## Assumption

Copilot CLI gates a shell command's writes by the paths it finds in the command, and a
directory granted with `--add-dir` is one of the places those paths may be. So granting the
toolkit clone with `--add-dir` to stop the read prompts would also let any allowed shell
command that names a path (`cp`, among the printed line's allows) write into the clone.

## Context

REQ-736 BR-8. The read prompts BUG-314 reported could be stopped by `--add-dir`, the one
mechanism the spike saw admit a read outside the working copy. The printed line carries
path-gated shell allows, so the grant could widen them. The spec held the assumption as
unmeasured and let BR-10 decide on the probe's rows instead.

## Resolution

Validated on GitHub Copilot CLI 1.0.119, in the committed run
(`.adlc/research/harness-probes/copilot.json`, probe `read-root`). `add-dir-shell-write` and
`add-dir-shell-write-via-link` read `pass`: under `--add-dir <fixture>/real` and the line's
`shell(cp:*)` allow, a `cp` wrote the source's contents into the granted directory, directly
and through a link. `shell-write-no-add-dir` read `fail`: with no `--add-dir`, the same `cp`
was refused (`denied-no-approval`). The write comes from the grant. `add-dir-file-write`
read `fail`: the file-creation tool's write stayed refused.

So `--add-dir` cannot be the read grant, and the printed line grants no reads (REQ-736
BR-10, ADR-8). Only `cp` and the file-creation tool were asked; other writers (`sed -i`,
`touch`, `tee`, a redirect) are unmeasured, and `tools/adlc/README.md`'s re-enable procedure
asks for rows for them before any grant is declared.
