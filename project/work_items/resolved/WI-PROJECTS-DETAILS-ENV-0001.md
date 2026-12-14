---
id: WI-PROJECTS-DETAILS-ENV-0001
title: 'Make projects --details report the configured Conda environment'
type: deliverable
status: resolved
blocked: false
blocked_reason: null
resolution: "Implemented and merged in PR #127 (commit da2c519): projects --details reports the Conda environment configured in [activation.environment], with tests and docs and backlog updates."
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
  - change_activation_behavior
  - create_or_modify_conda_environments
  - change_non_details_listing_output
artifacts_expected:
  - src/taurworks/manager.py
  - tests/manager_test.py
  - tests/cli_test.py
  - docs/reference/cli.md
  - docs/how-to/manage-projects.md
  - project/design/backlog.md
acceptance:
  - 'The details listing reports the environment named in [activation.environment], and whether it exists.'
  - 'A project with no configured environment is reported as none configured, regardless of any same-named Conda environment.'
  - 'An existing environment is labelled exists, never active.'
  - 'Docs no longer describe the name-based check, and the backlog entry is marked resolved.'
---

# WI-PROJECTS-DETAILS-ENV-0001: Make projects --details report the configured Conda environment

## Summary
`taurworks projects --details` (and `tw projects --details`) reports whether a
Conda environment *named after the project* exists. It should report the
environment the project is configured to activate.

## Problem / Context
`list_projects` in `src/taurworks/manager.py` computes the "Conda Env Exists"
line as `project["name"] in conda_envs`. It never reads
`[activation.environment]`, which `project env set` writes and activation uses.
A project whose environment has a different name shows `✘ (missing)` even when
activation works; a project with no configured environment shows `✔` if an
unrelated environment shares its name. The line also labels an existing
environment `active`, which reads as "currently activated".

Activation is unaffected; this is a misleading diagnostic. The docs currently
warn about it in `docs/reference/cli.md` and `docs/how-to/manage-projects.md`.

Prior art: no existing work item covers this. Demand: backlog entry "Make
`projects --details` check the configured Conda environment" in
`project/design/backlog.md`. `project_internals.activation_environment_from_config`
already parses and validates the configured environment and should be reused.

## Scope
The Conda line of the details listing, its tests, the two doc passages, and
the backlog entry.

## Required Changes
1. In `list_projects` (`src/taurworks/manager.py`), for each project read its
   config and resolve the configured environment with
   `project_internals.activation_environment_from_config`.
2. Replace the "Conda Env Exists" line with a "Conda Env" line that shows:
   - `<name> (exists)` or `<name> (missing)` when an environment is configured;
   - `none configured` when the project has no config or no
     `[activation.environment]`;
   - `invalid config (<error>)` when the config cannot be read or the
     environment table is invalid; the listing must still complete.
3. Do not run `conda env list` when no listed project has a configured
   environment.
4. Tests in `tests/manager_test.py` (patching `get_conda_environments`) for:
   configured and exists, configured and missing, differently named from the
   project, none configured with a same-named Conda environment present, and
   invalid config. Update the existing details tests in `tests/cli_test.py`
   for the new line.
5. Update `docs/reference/cli.md` (`taurworks projects`) and
   `docs/how-to/manage-projects.md` to describe the new behavior and remove
   the name-based caveat.
6. Mark the backlog entry resolved with a pointer to this work item.

## Non-Goals
- Changing activation, `project env set` or `project env show`.
- Changing the non-details listing.
- Creating, removing or validating Conda environments.
- Speeding up the file-count and size walk.

## Acceptance Criteria
- The details listing reports the environment named in
  `[activation.environment]`, and whether it exists.
- A project with no configured environment is reported as `none configured`,
  regardless of any same-named Conda environment.
- An existing environment is labelled `exists`, never `active`.
- Docs no longer describe the name-based check, and the backlog entry is
  marked resolved.

## Validation
- `./scripts/format --check --diff`
- `./scripts/lint`
- `./scripts/test`
- `./scripts/test-portability`
- `lrh validate`

## Risk Notes
- The line's label and wording change, which could break anything parsing
  the details output; it is human-oriented and no parser is known.
- Legacy projects whose environment is named after the project will now show
  `none configured` until an environment is set with `project env set`.
- `conda env list` reports environments outside the default envs directory by
  path, and `get_conda_environments` keeps only the basename; a name match is
  therefore approximate. Keep that behavior; do not rework it here.
