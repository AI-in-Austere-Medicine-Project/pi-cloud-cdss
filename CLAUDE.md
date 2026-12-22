# Rules for every session

Research prototype, simulation only. Owner: Andrew Azelton.

## Read only what the job needs
- v6 plan and rulings: docs/V6_PLAN.md. Check rules: docs/V6_CHECK_RULES.md. Findings: docs/V6_BETA_FINDINGS.md. Search them; do not read them whole.
- docs/WORK_ORDER.md and docs/REFERENCE.md are v5.1 history. Open them only for a v5.1 question.

## Never
- Commit .env, keys, tunnel credentials, voice recordings, the agency formulary or WMS text.
- Touch a live checkout, a running service, its .env, or ~/pocket-web.
- Loosen a gate, or change signed words, doses or cards. Signing is the owner's act.
- Regenerate protocol_index.json.
- Send project text to a cloud model, speech or embedding service from the product code.

## Every change
- One job per PR, in its own worktree, based on its target branch, never stacked.
- Failing test first, in its own commit. Full suite before pushing.
- Fix now only a wrong dose or a dangerous instruction. Log everything else as a finding.
- Doses, cards, routing and holds: replay with 0 newly released.
- Search and answers: write the pass mark first. One try. If it misses, stop and report.
- Replay output goes in <worktree>/replay-out/, with absolute paths.

## Merging
- You may merge your own PRs into v6, and v6 into v6-beta, when the full suite passes and nothing signed changed.
- The owner merges anything signed, anything on main, the public site and Pocket.

## Reporting
- End every job by saving a report to ~/report.txt: PR numbers, what changed, what failed, and what you need from the owner. Short and plain.
