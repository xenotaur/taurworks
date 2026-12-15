---
execution_id: 2026_12_15_06_51_02_BACKLOG_CONDA_UNKNOWN_AND_ATOMIC_WRITE
prompt_id: PROMPT(AD_HOC:BACKLOG_CONDA_UNKNOWN_AND_ATOMIC_WRITE)[2026-12-15T06:51:02+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/128
commit: 447faed4e5d0d49a0d5526b9d09e335c5bc4aee9
created_at: 2026-12-15T06:51:02+00:00
agent: claude_app
instruction_source: https://github.com/xenotaur/taurworks/pull/128
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Backlog-only change landed through `/lrh-land`: https://github.com/xenotaur/taurworks/pull/128
adds two deferred entries to `project/design/backlog.md`. This record was
created directly as `landed` at closeout because the PR had no execution
record.

# Result

- New entry: distinguish "Conda unavailable" from "environment missing".
- New entry: write the project config atomically. It documents a reachable
  config-loss case: `project working-dir set` on a directory whose name is
  not valid UTF-8 empties `.taurworks/config.toml`.
- PR #128 squash-merged as `447faed4e5d0d49a0d5526b9d09e335c5bc4aee9`,
  locked to verified head `d494760`, on the user's in-session authorization.

CHAIN-NOTE: cycles=1; stops=0; gates=[chain_init, merge_closeout]; self_review_rounds=0; friction=none; note="One Copilot thread: the atomic-write entry wrongly said the surrogate trigger was unreachable from the CLI; code path verified, entry corrected in d494760 and thread resolved. Codex reported no findings."

# Validation

- CI green on `d494760` (four `lint-and-test` checks) before merge.
- Zero unresolved review threads before merge.
- `lrh validate`: 0 errors after closeout.
- The config-loss case was confirmed by reading the code path and calling
  `write_project_config` directly; not reproduced end to end, because macOS
  refuses to create a directory with a non-UTF-8 name.

# Follow-up

- None filed; both items remain deferred backlog entries with no work item.
