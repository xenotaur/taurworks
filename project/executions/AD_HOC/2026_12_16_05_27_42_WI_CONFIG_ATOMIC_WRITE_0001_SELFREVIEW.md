---
execution_id: 2026_12_16_05_27_42_WI_CONFIG_ATOMIC_WRITE_0001_SELFREVIEW
prompt_id: PROMPT(AD_HOC:WI_CONFIG_ATOMIC_WRITE_0001_SELFREVIEW)[2026-12-16T05:27:42+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_16_05_27_42_WI_CONFIG_ATOMIC_WRITE_0001
pr: https://github.com/xenotaur/taurworks/pull/130
commit: 8ad7a3fead92ce50fdcac23b0822c9892d06cbee
created_at: 2026-12-16T05:27:42+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-CONFIG-ATOMIC-WRITE-0001.md
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Diff-mode `/lrh-self-review` pass (report-only, no `--apply`) over the
uncommitted implementation of `WI-CONFIG-ATOMIC-WRITE-0001`, run before the PR was opened. A
cold-context subagent reviewed the change against the work item. This record
was written after the PR was opened, so `pr:` and `rerun_of:` were set at
creation.

# Result

No blocking findings. Three should-fix findings, all fixed before commit:

- One combined `fchown(uid, gid)` lost the group whenever the owner could not
  be restored. Confirmed by reading: only root can change the owner, so the
  whole call fails for anyone else. Group and owner are now set separately,
  and group access is dropped if the group cannot be restored.
- Only `PermissionError` was suppressed around `fchown`; now `OSError`.
- The ownership branch had no tests; four were added.

Nits:

- `scaffold_project_metadata` did not handle the refusal on first creation;
  fixed, with a test. `manager._write_initial_project_config` has the same
  gap and was left.
- ACLs and extended attributes are not carried over; now in the docstring.
- `os.access` checks the real uid, not the effective uid; no change.

# Validation

- `./scripts/format --check --diff`, `./scripts/lint`: clean.
- `./scripts/test`, `./scripts/test-portability`: 432 tests, OK.
- `lrh validate`: 0 errors, 0 warnings.

# Follow-up

- The reviewer could not check Linux, real root, or a file genuinely owned by
  another user.
