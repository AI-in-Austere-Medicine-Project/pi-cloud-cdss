# Rules for every session

Research prototype, simulation only. Owner: Andrew Azelton.

## Read only what the job needs
- v6 plan and rulings: docs/V6_PLAN.md. Check rules: docs/V6_CHECK_RULES.md. Findings: docs/V6_BETA_FINDINGS.md, on the v6 branch. Search them; do not read them whole.
- docs/WORK_ORDER.md and docs/REFERENCE.md are v5.1 history. Open them only for a v5.1 question.

## Never
- Commit .env, keys, tunnel credentials, voice recordings, the agency formulary or WMS text.
- Touch a live checkout, a running service, its .env, or ~/pocket-web.
- Loosen a gate, or change signed words, doses or cards. Signing is the owner's act.
- Serve a missing, unsigned or uncited value. It holds.
- Leave signed content changed but unsigned. If a job needs that, stop and ask.
- Regenerate protocol_index.json.
- Send project text to a cloud model, speech or embedding service from the product code.

## v6 is frozen (owner, 2026-12-26)
- No change to v6 or v6-beta unless it is a wrong dose or a dangerous instruction. This starts at v6.0-beta.5 and holds until the owner lifts it.
- Log everything else as a finding in docs/V6_BETA_FINDINGS.md, on the v6 branch. Logging a finding is allowed.
- Not sure if it is dangerous? Do not change it. Log it and ask the owner.
- Never move or reuse the tags v6.0-beta.4 and v6.0-beta.5.

## Every change
- One job per PR, in its own worktree, based on its target branch, never stacked.
- Failing test first, in its own commit. Full suite before pushing.
- Fix now only a wrong dose or a dangerous instruction. Log everything else as a finding in docs/V6_BETA_FINDINGS.md, on the v6 branch.
- Doses, cards, routing and holds: replay with 0 newly released.
- Search and answers: write the pass mark first. One try. If it misses, stop and report.
- Replay output always goes in ~/edgecdss-replays/<job>/, with absolute paths. It can hold WMS text.
- Replay output never goes in a worktree, the main checkout, /tmp or a shared folder.
- The dose check stays indication-specific.
- Wording and format changes must not change what is decided, held or dosed.
- An answer that moves between held and served is quoted in the report for the owner to approve.
- Test servers run on their own port, never the live service.
- If a model, key or file is missing, record it and stop that part. Never substitute.

## Merging
- You may merge your own PRs into v6, and v6 into v6-beta, when the full suite passes and nothing signed changed.
- The owner merges anything signed, anything on main, the public site and Pocket.

## Reporting
- End every job by saving a report to ~/report.txt: PR numbers, what changed, what failed, and what you need from the owner. Short and plain.
- Say anything you found that was not asked for.
