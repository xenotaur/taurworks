---
execution_id: 2026_12_24_21_13_56_PATH_OUTPUT_EDGE_CASES
prompt_id: PROMPT(AD_HOC:PATH_OUTPUT_EDGE_CASES)[2026-12-24T21:13:56+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/136
commit: 83a9153f77ed495e7b0dc31069a2947ae20f14dd
created_at: 2026-12-24T21:13:56+00:00
agent: claude_app
instruction_source: https://github.com/xenotaur/taurworks/pull/136
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Direct fix, at the user's request, for two edge cases noted when
`WI-NON-UTF8-PATHS-0001` landed in PR #135. No work item was filed; this
record was created at closeout, already `landed`.

# Result

- https://github.com/xenotaur/taurworks/pull/136 squash-merged as `83a9153f77ed495e7b0dc31069a2947ae20f14dd`,
  locked to verified head `858b5aa`, executed by the agent on the user's
  in-session authorization.
- `project create` and `project refresh` report a file-system refusal
  (`ProjectScaffoldError`) in one error line and exit 1.
- `root`, `working` and `project activate --shell` write the path's
  file-system bytes, so a non-ASCII path prints on an ASCII-only stdout.

CHAIN-NOTE: cycles=0; stops=0; gates=[merge_closeout]; self_review_rounds=0; friction=none; note="No review threads. Codex reviewed the head commit with no findings. Copilot posted no review; merged on the user's approval without it. No pre-PR self-review was run for this small change."

# Validation

- CI green on `858b5aa` (four `lint-and-test` checks, 459 tests) before merge.
- Zero review threads before merge.
- `lrh validate`: 0 errors after closeout.

# Follow-up

- A partly created project is not rolled back if a later scaffolding step
  fails, and the message does not say how far it got.
- The legacy `taurworks create` and `taurworks refresh` still raise on an
  `OSError` other than the non-UTF-8 name they refuse.
