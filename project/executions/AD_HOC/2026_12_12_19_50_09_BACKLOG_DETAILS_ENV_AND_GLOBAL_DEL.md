---
execution_id: 2026_12_12_19_50_09_BACKLOG_DETAILS_ENV_AND_GLOBAL_DEL
prompt_id: PROMPT(AD_HOC:BACKLOG_DETAILS_ENV_AND_GLOBAL_DEL)[2026-12-12T19:50:09+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/125
commit: ecf225d7e9a2fb9c1f3ebd3cfd2c0f6db8a7bb74
created_at: 2026-12-12T19:50:09+00:00
agent: claude_app
instruction_source: https://github.com/xenotaur/taurworks/pull/125
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Backlog-only change landed through `/lrh-land`:
https://github.com/xenotaur/taurworks/pull/125 adds two deferred entries to
`project/design/backlog.md`. This record was created directly as `landed`
at closeout because the PR had no execution record.

# Result

- New entry: `projects --details` checks for a Conda environment named
  after the project rather than the configured one.
- New entry: the global-config writer leaves U+007F (DEL) unescaped.
- PR #125 squash-merged as `ecf225d7e9a2fb9c1f3ebd3cfd2c0f6db8a7bb74`,
  locked to verified head `9a9ba84`, on the user's in-session authorization.

CHAIN-NOTE: cycles=1; stops=0; gates=[chain_init, merge_closeout]; self_review_rounds=0; friction=none; note="One Copilot thread: the DEL entry overstated the effect, since the format-preserving writers re-parse before writing and refuse the update; verified, fixed in 9a9ba84 and resolved. Codex reported no findings."

# Validation

- CI green on `9a9ba84` (four `lint-and-test` checks) before merge.
- Zero unresolved review threads before merge.
- `lrh validate`: 0 errors after closeout.

# Follow-up

- None; both items remain deferred backlog entries with no work item.
