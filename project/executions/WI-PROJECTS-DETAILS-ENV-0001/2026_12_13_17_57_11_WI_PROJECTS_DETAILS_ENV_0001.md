---
execution_id: 2026_12_13_17_57_11_WI_PROJECTS_DETAILS_ENV_0001
prompt_id: PROMPT(WI-PROJECTS-DETAILS-ENV-0001:WI_PROJECTS_DETAILS_ENV_0001)[2026-12-13T17:31:29+00:00]
work_item: WI-PROJECTS-DETAILS-ENV-0001
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/127
commit: da2c51975436b25a716e855440a4f680cc5961af
created_at: 2026-12-13T17:57:11+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-PROJECTS-DETAILS-ENV-0001.md
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Implementation of `WI-PROJECTS-DETAILS-ENV-0001`, run through
`/lrh-execute` (inline `/lrh-implement`): make `taurworks projects --details`
report the Conda environment configured in `[activation.environment]`.

# Result

- `src/taurworks/manager.py`: new `configured_conda_environment` and
  `describe_conda_environment`; `list_projects` prints a "Conda Env" line
  (`NAME (exists)`, `NAME (missing)`, `none configured`,
  `invalid config (...)`) and runs `conda env list` only when a listed
  project configures an environment.
- `tests/manager_test.py`, `tests/cli_test.py`: six new tests and one
  updated test.
- `docs/reference/cli.md`, `docs/how-to/manage-projects.md`: updated.
- `project/design/backlog.md`: entry marked resolved.
- PR opened: https://github.com/xenotaur/taurworks/pull/127 (commit `b84043f`).
- Pre-PR diff-mode self-review: no blocking findings (see the `_SELFREVIEW`
  record in `AD_HOC`).

# Validation

- `./scripts/format --check --diff`, `./scripts/lint`: clean.
- `./scripts/test`, `./scripts/test-portability`: 413 tests, OK.
- `lrh validate`: 0 errors, 0 warnings.
- Manual: a project configured with `base` shows `Conda Env: base (exists)`;
  an unconfigured project shows `Conda Env: none configured`.

# Follow-up

- When `conda` cannot be run, configured environments show `missing`
  rather than "unknown"; documented, not changed.
- Landing (review, merge, closeout) follows under `/lrh-land`.
