---
execution_id: 2026_12_31_07_50_47_LEGACY_CREATE_CONDA
prompt_id: PROMPT(AD_HOC:LEGACY_CREATE_CONDA)[2026-12-31T07:50:46+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/138
commit: c90d83db9afcca90efb322b1901e0e8c112ef8a2
created_at: 2026-12-31T07:50:47+00:00
agent: claude_app
instruction_source: https://github.com/xenotaur/taurworks/pull/138
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Direct fix, at the user's request, for two gaps in the legacy `--create-env`
path noted when PRs #134 and #137 landed. No work item was filed; this record
was created at closeout, already `landed`.

# Result

- https://github.com/xenotaur/taurworks/pull/138 squash-merged as `c90d83db9afcca90efb322b1901e0e8c112ef8a2`,
  locked to verified head `fac33ff`, executed by the agent on the user's
  in-session authorization.
- `taurworks create --create-env` lists Conda environments first and keeps
  an existing one, through the helper it now shares with `refresh`.
- A non-zero exit from the Conda command that creates the environment is
  reported in one error line with a retry command that keeps `--python`,
  `--packages` and `--file`.

CHAIN-NOTE: cycles=1; stops=0; gates=[merge_closeout]; self_review_rounds=0; friction=minor; note="Codex raised one P2 finding on the first commit (retry command dropped environment options); fixed in d4bff82, thread replied and resolved. d4bff82 was pushed with two failing tests; fac33ff corrected the stale test. Codex did not re-review the fix commits and Copilot posted no review; merged on the user's approval with that stated."

# Validation

- CI green on `fac33ff` (four `lint-and-test` checks, 469 tests) before merge.
- One review thread, resolved before merge.
- Run by hand against a real Conda install: an existing environment was
  kept; an impossible `--python 99.99` gave the error line and exit 1.
- `lrh validate`: 0 errors after closeout.

# Follow-up

- None identified.
