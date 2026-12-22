---
execution_id: 2026_12_22_21_03_32_WI_NON_UTF8_PATHS_0001_SELFREVIEW
prompt_id: PROMPT(AD_HOC:WI_NON_UTF8_PATHS_0001_SELFREVIEW)[2026-12-22T21:03:32+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_22_21_03_32_WI_NON_UTF8_PATHS_0001
pr: https://github.com/xenotaur/taurworks/pull/135
commit: ed3bbeae43977fbb1da3cb1068d5d86a76c130b3
created_at: 2026-12-22T21:03:32+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-NON-UTF8-PATHS-0001.md
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Diff-mode `/lrh-self-review` pass (report-only, no `--apply`) over the
uncommitted implementation of `WI-NON-UTF8-PATHS-0001`, run before the PR was opened. A
cold-context subagent reviewed the change against the work item. This record
was written after the PR was opened, so `pr:` and `rerun_of:` were set at
creation.

# Result

No blocking findings. One should-fix finding, fixed before commit:

- `_configure_output_streams` overwrote the stream's error handler
  unconditionally. Under the C locale Python's stdout handler is already
  `surrogateescape`, so readable output changed there from the original
  bytes to escapes, against the work item's risk note. Confirmed by running
  `python3 -c 'import sys; print(sys.stdout.errors)'` under `LC_ALL=C`. Only
  a `strict` stream is changed now, `_print_exact` restores the previous
  handler, and a test covers it.

Nits left: `_print_exact` prints with the current handler if the switch does
not take, which a real `sys.stdout` cannot hit; the `--shell` failure text
also goes out byte-exact; `ascii()` in the name error also escapes valid
non-ASCII characters.

The reviewer ran the new tests against `origin/master`'s source: all fail
there except the guard test. By reading the resolution code paths, the
reviewer expects the three Linux-only tests to pass; that was not run.

# Validation

- `./scripts/format --check --diff`, `./scripts/lint`: clean.
- `./scripts/test`, `./scripts/test-portability`: 455 tests, OK, 3 skipped.
- `lrh validate`: 0 errors, 0 warnings.

# Follow-up

- The fix made after the review was not reviewed again before the PR.
