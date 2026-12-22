---
id: WI-CONDA-UNAVAILABLE-0001
title: 'Report "Conda unavailable" instead of "environment missing"'
type: deliverable
status: resolved
blocked: false
blocked_reason: null
resolution: "Implemented and merged in PR #134 (commit 0c3c756): get_conda_environments raises CondaUnavailableError, the detail listing shows unknown instead of missing, and refresh --create-env stops without creating an environment."
related_focus:
  - FOCUS-CURRENT
related_roadmap:
  - ROADMAP-INIT
related_workstreams: []
related_design:
  - project/design/backlog.md
depends_on: []
blocked_by: []
expected_actions:
  - edit_file
  - run_tests
  - create_pr
forbidden_actions:
  - force_push
  - delete_branch
  - add_third_party_dependency
  - invoke_real_conda_in_tests
artifacts_expected:
  - src/taurworks/manager.py
  - tests/manager_test.py
  - docs/reference/cli.md
  - project/design/backlog.md
acceptance:
  - 'taurworks projects --details never shows an environment as missing when the Conda environment list could not be fetched.'
  - 'With --create-env, no conda create command runs when the Conda environment list could not be fetched; the command exits non-zero with a clear error.'
  - 'Output and behavior are unchanged when conda env list succeeds.'
---

# WI-CONDA-UNAVAILABLE-0001: Report "Conda unavailable" instead of "environment missing"

## Summary
`get_conda_environments` returns an empty set both when Conda has no
environments and when `conda env list` could not be run. Callers then treat
"unknown" as "does not exist". Make the helper signal failure, show the
truthful state in the project listing, and stop `--create-env` when the
environment list is unknown.

## Problem / Context
`get_conda_environments` in `src/taurworks/manager.py` catches every failure of
`conda env list` (not on `PATH`, non-zero exit, timeout), prints
`Warning: Could not fetch Conda environments: ...`, and returns `set()`. It has
two callers:

- `list_projects` (`taurworks projects --details`) passes the set to
  `describe_conda_environment`, which prints `NAME (missing)` for every
  configured environment. `docs/reference/cli.md` documents this.
- `create_conda_environment`, reached from `refresh_project` with
  `--create-env`, uses it as the existence check. When the list is unknown it
  goes on to run `conda create --name NAME ... -y`. After a timeout Conda may
  be working and the environment may already exist. What Conda then does to
  the existing environment has not been verified; it may replace it.

Decision recorded here: when the environment list cannot be fetched,
`--create-env` stops with an error and creates nothing. Creating an environment
is the mutating step, so it must not run on a guess.

Prior art: no existing work item covers this, and nothing outside the standard
library is needed. `WI-PROJECTS-DETAILS-ENV-0001` deliberately left the helper
alone. Demand: backlog entry 'Distinguish "Conda unavailable" from
"environment missing"' in `project/design/backlog.md`.

## Scope
`get_conda_environments` and its two callers in `src/taurworks/manager.py`.

## Required Changes
1. Add `CondaUnavailableError` to `manager.py`. `get_conda_environments` raises
   it, with the reason as its message, when `conda env list` cannot be run,
   exits non-zero, or times out. It no longer prints the warning itself.
2. `list_projects` catches the error, prints the existing warning line once,
   and shows `NAME (unknown: conda unavailable)` for each configured
   environment. `describe_conda_environment` takes the unknown state
   explicitly; it must not be inferred from an empty set.
3. `create_conda_environment` lets the caller report the error:
   `refresh_project --create-env` prints a clear message to stderr and exits
   non-zero without running any `conda create` or `conda env create` command.
4. Tests in `tests/manager_test.py`: Conda not found, non-zero exit, and
   timeout, for the listing and for the create path; and the unchanged
   success path. Replace the existing timeout test that expects an empty set.
5. Update the `taurworks projects` text in `docs/reference/cli.md`.
6. Mark the backlog entry resolved with a pointer to this work item.

## Non-Goals
- Changing `create_project` (`taurworks create`), which runs `conda create`
  through its own inline code and does not call this helper.
- Checking for Conda before the metadata steps of `refresh` run.
- Supporting environment managers other than Conda.
- Changing how `tw activate` handles a missing environment.

## Acceptance Criteria
- `taurworks projects --details` never shows an environment as `missing` when
  the Conda environment list could not be fetched.
- With `--create-env`, no `conda create` command runs when the Conda
  environment list could not be fetched; the command exits non-zero with a
  clear error.
- Output and behavior are unchanged when `conda env list` succeeds.

## Validation
- `./scripts/format --check --diff`
- `./scripts/lint`
- `./scripts/test`
- `./scripts/test-portability`
- `lrh validate`

## Risk Notes
- Tests patch `get_conda_environments` with `return_value=set()` in several
  places; check each still means "Conda works and has no environments".
- `refresh --create-env` has already created the project and `.taurworks`
  directories by the time the Conda step runs. Stopping there leaves them in
  place, which matches what a failed `conda create` leaves today.
- Scripts that parse the listing may match on `(missing)`; the new text is a
  third value on the same line.
