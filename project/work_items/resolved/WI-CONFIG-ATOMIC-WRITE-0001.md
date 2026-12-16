---
id: WI-CONFIG-ATOMIC-WRITE-0001
title: 'Write project and global config atomically so a failed write cannot empty them'
type: deliverable
status: resolved
blocked: false
blocked_reason: null
resolution: "Implemented and merged in PR #130 (commit 8ad7a3f): every project and global config write is atomic, and values that cannot be encoded as UTF-8 are refused before anything is written."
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
  - change_config_schema_or_toml_output
  - follow_or_replace_symlinked_config
  - add_third_party_dependency
artifacts_expected:
  - src/taurworks/atomic_write.py
  - src/taurworks/project_internals.py
  - src/taurworks/global_config.py
  - tests/atomic_write_test.py
  - tests/project_internals_test.py
  - tests/global_config_test.py
  - project/design/backlog.md
acceptance:
  - 'A config write that fails for any reason leaves the previous file byte-identical.'
  - 'A value that cannot be encoded as UTF-8 is refused with ProjectConfigError or GlobalConfigError before anything is written.'
  - 'Successful writes produce the same bytes as before and keep the existing file mode.'
  - 'No temporary file is left behind after a success or a handled failure.'
---

# WI-CONFIG-ATOMIC-WRITE-0001: Write project and global config atomically so a failed write cannot empty them

## Summary
Taurworks writes its config files with `Path.write_text`, which truncates the
file before the new content is encoded and written. A failure after that point
leaves an empty or partial config. Write to a temporary file and swap it into
place instead, and refuse unencodable values up front.

## Problem / Context
`write_project_config` in `src/taurworks/project_internals.py` and the writers
in `src/taurworks/global_config.py` all end in `write_text(...)`.

A reachable trigger is a path that is not valid UTF-8, which typical Linux
filesystems allow. Python represents such a name with a lone surrogate
(`"sub\udcff"`), and encoding it raises `UnicodeEncodeError` after truncation:

- Project config: `project working-dir set` accepts any existing directory
  under the project root, so it reaches the writer with such a name.
- Global config: `write_project_root_preserving_config` re-parses its text with
  `tomllib.loads`, which accepts the surrogate in a `str`, and then truncates.
  This file holds the workspace root, project registry and trust records.

Both truncations were reproduced by calling the writers directly. Neither was
reproduced end to end, because macOS refuses to create such a directory.
Callers catch `ProjectConfigError`, `GlobalConfigError`, `OSError` and
`TOMLDecodeError`, not `UnicodeEncodeError`, so the user would also see a
traceback. A killed process or full disk can cause the same loss.

Prior art: no existing work item covers this, and the standard library
(`tempfile`, `os.replace`) is sufficient. Demand: backlog entry "Write the
project config atomically" in `project/design/backlog.md`, which currently
describes only the project config as affected.

## Scope
Every write of `.taurworks/config.toml` and of the global config file.

## Required Changes
1. Add a helper in `src/taurworks/atomic_write.py` that encodes the full text
   as UTF-8 first, writes it to a temporary file in the destination directory,
   then moves it over the destination with `os.replace`. It must:
   - remove the temporary file if any step fails;
   - keep the mode of an existing file, and give a new file the mode
     `write_text` would have given it;
   - raise `PermissionError` when an existing destination is not writable,
     since `os.replace` alone would replace a read-only file.
2. Use it in `write_project_config`, and convert an encoding failure to
   `ProjectConfigError` with a message that is itself printable.
3. Use it for every config write in `global_config.py`, converting an encoding
   failure to `GlobalConfigError` in the same way.
4. Keep the existing symlink refusals and the `tomllib.loads` checks.
5. Tests: unencodable value, simulated failure during write and during
   `os.replace`, mode preserved, new-file mode, read-only destination refused,
   and no leftover temporary file. Cover both the project and global writers.
6. Update the backlog entry: note that the global config was also affected,
   and mark it resolved with a pointer to this work item.

## Non-Goals
- Supporting non-UTF-8 paths in config; they are refused, not stored.
- Fixing command output that fails to print such a path.
- Locking against concurrent Taurworks processes.
- Changing the shell-helper writes in `setup_command.py`.
- Escaping U+007F in the global writer (separate backlog entry).

## Acceptance Criteria
- A config write that fails for any reason leaves the previous file
  byte-identical.
- A value that cannot be encoded as UTF-8 is refused with `ProjectConfigError`
  or `GlobalConfigError` before anything is written.
- Successful writes produce the same bytes as before and keep the existing
  file mode.
- No temporary file is left behind after a success or a handled failure.

## Validation
- `./scripts/format --check --diff`
- `./scripts/lint`
- `./scripts/test`
- `./scripts/test-portability`
- `lrh validate`

## Risk Notes
- `os.replace` gives the file a new inode, so hard links to a config are
  broken. Symlinked configs are already refused.
- The write now needs permission to create files in the config directory, not
  only to write the config file.
- macOS cannot create the triggering directory name, so test at the writer
  level instead of skipping.
- Commands can still end in a traceback when they print such a path under a
  UTF-8 locale. The config must be intact when that happens.
