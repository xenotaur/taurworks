---
execution_id: 2026_12_17_00_58_58_BACKLOG_NON_UTF8_PATH_CRASHES
prompt_id: PROMPT(AD_HOC:BACKLOG_NON_UTF8_PATH_CRASHES)[2026-12-17T00:58:57+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/131
commit: 7f73adec54be12ffa306bd0bdebacad0043f84ed
created_at: 2026-12-17T00:58:58+00:00
agent: claude_app
instruction_source: https://github.com/xenotaur/taurworks/pull/131
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Backlog-only change landed through `/lrh-land`: https://github.com/xenotaur/taurworks/pull/131
adds one deferred entry to `project/design/backlog.md`. This record was
created directly as `landed` at closeout because the PR had no execution
record.

# Result

- New entry: "Handle non-UTF-8 paths without a traceback". It covers the crash
  when a command prints such a path, and the uncaught `ProjectConfigError`
  when a project is created with such a name.
- PR #131 squash-merged as `7f73adec54be12ffa306bd0bdebacad0043f84ed`,
  locked to verified head `6172815`, on the user's in-session authorization.

CHAIN-NOTE: cycles=0; stops=0; gates=[chain_init, merge_closeout]; self_review_rounds=0; friction=none; note="No review threads: Copilot recommended approval and Codex reported no findings."

# Validation

- CI green on `6172815` (four `lint-and-test` checks) before merge.
- Zero review threads before merge.
- `lrh validate`: 0 errors after closeout.
- The printing crash was reproduced with a real command. The creation crash
  was reproduced only by calling `_write_initial_project_config` with a faked
  name, because macOS refuses to create such a directory.

# Follow-up

- None filed; the item remains a deferred backlog entry with no work item.
