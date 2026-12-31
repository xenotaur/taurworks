---
execution_id: 2026_12_31_06_31_15_SETUP_FAILURE_REPORTING
prompt_id: PROMPT(AD_HOC:SETUP_FAILURE_REPORTING)[2026-12-31T06:31:15+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/137
commit: 43732836367858bf601dc8d0dc037388ca0c6f9b
created_at: 2026-12-31T06:31:15+00:00
agent: claude_app
instruction_source: https://github.com/xenotaur/taurworks/pull/137
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Direct fix, at the user's request, for the two gaps listed as not covered in
PR #136. No work item was filed; this record was created at closeout, already
`landed`.

# Result

- https://github.com/xenotaur/taurworks/pull/137 squash-merged as `43732836367858bf601dc8d0dc037388ca0c6f9b`,
  locked to verified head `b2ab1e9`, executed by the agent on the user's
  in-session authorization.
- A file-system refusal during `project create` or `project refresh` now
  reports what the run had already created (left in place) or that nothing
  was created. Nothing is removed.
- The legacy `taurworks create` and `taurworks refresh` report an `OSError`
  in one error line and exit 1.

CHAIN-NOTE: cycles=0; stops=0; gates=[merge_closeout]; self_review_rounds=0; friction=minor; note="No review threads. Codex reviewed the head commit with no findings. Copilot posted no review; merged on the user's approval without it. No pre-PR self-review was run. The scratchpad was cleaned mid-run, removing the wait script and the uncommitted run journal."

# Validation

- CI green on `b2ab1e9` (four `lint-and-test` checks, 465 tests) before merge.
- Zero review threads before merge.
- `lrh validate`: 0 errors after closeout.

# Follow-up

- A non-zero exit from `conda create` in the legacy `create --create-env`
  still ends in a `CalledProcessError` traceback; not in the backlog.
- `taurworks create --create-env` runs `conda create` with no existence
  check; not in the backlog.
