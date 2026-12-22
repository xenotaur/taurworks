---
execution_id: 2026_12_22_08_19_29_WI_CONDA_UNAVAILABLE_0001_SELFREVIEW
prompt_id: PROMPT(AD_HOC:WI_CONDA_UNAVAILABLE_0001_SELFREVIEW)[2026-12-22T08:19:29+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_22_08_19_29_WI_CONDA_UNAVAILABLE_0001
pr: https://github.com/xenotaur/taurworks/pull/134
commit: 0c3c756c95c1fe283c7f25373277b0e0cae7ad51
created_at: 2026-12-22T08:19:29+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-CONDA-UNAVAILABLE-0001.md
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Diff-mode `/lrh-self-review` pass (report-only, no `--apply`) over the
uncommitted implementation of `WI-CONDA-UNAVAILABLE-0001`, run before the PR was opened. A
cold-context subagent reviewed the change against the work item. This record
was written after the PR was opened, so `pr:` and `rerun_of:` were set at
creation.

# Result

No blocking findings. Two should-fix findings, both fixed before commit:

- The 2-second `conda env list` timeout, chosen for the read-only listing,
  had become a hard failure for `refresh --create-env`. Confirmed by reading
  `manager.py`. The create path now waits 30 seconds.
- `docs/how-to/manage-projects.md` still listed only `exists` and `missing`.

Nits fixed: Conda's stderr was dropped from the non-zero-exit message; the
create-path test did not cover `--file`; a doc line was overlong; a stale
line in `project/audits/side_effects.md`. Nits left: the listing warning
still goes to stdout, and no test drives `cli.main` for this path.

The reviewer ran the new tests against the old `manager.py`: the three
failure-path tests failed there, as they should.

# Validation

- `./scripts/format --check --diff`, `./scripts/lint`: clean.
- `./scripts/test`, `./scripts/test-portability`: 440 tests, OK.
- `lrh validate`: 0 errors, 0 warnings.

# Follow-up

- The fixes made after the review were not reviewed again before the PR.
