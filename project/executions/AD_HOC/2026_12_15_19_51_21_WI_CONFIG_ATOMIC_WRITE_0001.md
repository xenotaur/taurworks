---
execution_id: 2026_12_15_19_51_21_WI_CONFIG_ATOMIC_WRITE_0001
prompt_id: PROMPT(AD_HOC:WI_CONFIG_ATOMIC_WRITE_0001)[2026-12-15T16:42:51+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/129
commit: aeb7ab448880533bc4e07ec8a6f43119245a91fe
created_at: 2026-12-15T19:51:21+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-CONFIG-ATOMIC-WRITE-0001.md
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Creation of work item `WI-CONFIG-ATOMIC-WRITE-0001` via the `/lrh-work-item`
workflow: write the project and global config atomically so a failed write
cannot empty them. This record documents the creation of the planning
artifact, not its implementation.

# Result

- Created `project/work_items/proposed/WI-CONFIG-ATOMIC-WRITE-0001.md` (type
  `deliverable`, status `proposed`, no workstream), confirmed by the user
  before writing.
- PR opened: https://github.com/xenotaur/taurworks/pull/129.
- Prior-art check: no existing work item; demand recorded in the backlog
  entry "Write the project config atomically".
- Research reproduced the same truncation in
  `global_config.write_project_root_preserving_config` (49 bytes to 0), which
  the backlog entry does not mention, so the scope covers both config files.

# Validation

- `lrh validate`: 0 errors, 0 warnings.
- `lrh work-items readiness WI-CONFIG-ATOMIC-WRITE-0001`: `prompt_ready: yes`,
  no blocking items or warnings.

# Follow-up

- Implement the work item once this PR is merged.
- Commands can crash while printing a path that is not valid UTF-8 under a
  UTF-8 locale; a non-goal of this work item and not in the backlog.
