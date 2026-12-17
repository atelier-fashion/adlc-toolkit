# REQ-745 — BR-13 replay

The router replayed over every recorded panel run that names which reviewers raised each
finding. There is one: the REQ-744 pilot's `old-panel.json`, the full six-reviewer panel on
REQ-740's diff (`f626aac^1..f626aac`), 35 findings with `raisedBy`, three of them upheld by
the arbiter (F1, F2, F3).

## Command

```sh
python3 -E tools/adlc/panel_route.py replay \
  --panel .adlc/specs/REQ-744-phase-5-diff-digest-and-single-owner-panel/pilot/old-panel.json \
  --root . --base f626aac^1 --head f626aac
```

## Output (exit 0)

```
panel replay: whole panel dispatched (.gitignore is a path no rule classifies (BR-3))
rule security-prose-only fired 0
rule security-prose-only not exercised
rule tests-no-testable-source fired 0
rule tests-no-testable-source not exercised
rule architecture-single-component fired 0
rule architecture-single-component not exercised
rule quality-generated-only fired 0
rule quality-generated-only not exercised
```

## Reading

- **Lost findings: none.** No upheld finding's `raisedBy` holds only reviewers the router
  would have skipped. F3, upheld and raised by security-auditor alone, is kept: the router
  dispatches security-auditor on this diff.
- **Why nothing is skipped.** REQ-740's diff touches `.gitignore`, a path no class covers, so
  the whole panel is dispatched (BR-3). Without it, no rule would fire either: the diff
  carries Python, JavaScript and shell source (security-auditor and quality-reviewer),
  test files and the sources they name (test-auditor), and spans many components
  (architecture-reviewer).
- **No rule has recorded evidence of no loss.** All four rules — `security-prose-only`,
  `tests-no-testable-source`, `architecture-single-component` and `quality-generated-only` —
  fired on no replayed run. The replay shows only that the router loses nothing on a
  code-heavy diff, where it skips nothing. It says nothing about a docs-only or
  single-component diff, where the rules do fire. The evidence for each rule's skips is
  its unit tests (`tools/adlc/tests/test_panel_route.py`) and the `verify.panel` record of
  each later run, which the PR body lists and `check-run-outcomes.sh --skips` counts.
