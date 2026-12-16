---
execution_id: 2026_12_16_05_27_42_WI_CONFIG_ATOMIC_WRITE_0001
prompt_id: PROMPT(WI-CONFIG-ATOMIC-WRITE-0001:WI_CONFIG_ATOMIC_WRITE_0001)[2026-12-16T04:56:03+00:00]
work_item: WI-CONFIG-ATOMIC-WRITE-0001
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/130
commit: 8ad7a3fead92ce50fdcac23b0822c9892d06cbee
created_at: 2026-12-16T05:27:42+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-CONFIG-ATOMIC-WRITE-0001.md
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Implementation of `WI-CONFIG-ATOMIC-WRITE-0001`, run through `/lrh-execute` (inline
`/lrh-implement`): write the project and global config atomically so a failed
write cannot empty them.

# Result

- `src/taurworks/atomic_write.py` (new): `encode_utf8` and `replace_file`.
- `src/taurworks/project_internals.py`, `src/taurworks/global_config.py`:
  every config write uses the helper; unencodable values are refused with
  `ProjectConfigError` or `GlobalConfigError`. `scaffold_project_metadata`
  reports a refused first write as a warning.
- `tests/atomic_write_test.py` (new), `tests/project_internals_test.py`,
  `tests/global_config_test.py`: new tests.
- `project/design/backlog.md`: entry corrected and marked resolved.
- PR opened: https://github.com/xenotaur/taurworks/pull/130 (commit `8a7b093`).
- Pre-PR diff-mode self-review: no blocking findings; three should-fix
  findings fixed (see the `_SELFREVIEW` record in `AD_HOC`).

# Validation

- `./scripts/format --check --diff`, `./scripts/lint`: clean.
- `./scripts/test`, `./scripts/test-portability`: 432 tests, OK.
- `lrh validate`: 0 errors, 0 warnings.
- Reproduction against `write_project_root_preserving_config`: 49 bytes to 0
  before the change, 49 bytes kept after it.
- Not tested: a real non-UTF-8 directory (macOS refuses to create one), or a
  config owned by another user (ownership calls were faked).

# Follow-up

- `manager._write_initial_project_config` does not catch `ProjectConfigError`,
  so `create` can still end in a traceback for an unencodable project name.
- Commands can still fail while printing a path that is not valid UTF-8.
- Landing (review, merge, closeout) follows under `/lrh-land`.
