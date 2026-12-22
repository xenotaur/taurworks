---
id: WI-NON-UTF8-PATHS-0001
title: 'Handle non-UTF-8 paths without a traceback'
type: deliverable
status: resolved
blocked: false
blocked_reason: null
resolution: "Implemented and merged in PR #135 (commit ed3bbea): strict output streams escape non-UTF-8 paths instead of raising, root/working/--shell print them byte for byte, and create/refresh refuse a non-UTF-8 project name before writing anything."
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
  - change_config_schema_or_toml_output
  - store_non_utf8_paths_in_config
artifacts_expected:
  - src/taurworks/cli.py
  - src/taurworks/manager.py
  - tests/cli_test.py
  - tests/manager_test.py
  - project/design/backlog.md
acceptance:
  - 'No taurworks command ends in a UnicodeEncodeError traceback because a path or argument is not valid UTF-8.'
  - 'project activate --shell emits the original bytes of such a path, so tw activate reaches the right directory.'
  - 'root and working print the original bytes of such a path on stdout, so command substitution yields the right path.'
  - 'create and refresh with a project name that cannot be encoded exit non-zero with a clear error and create no directories.'
---

# WI-NON-UTF8-PATHS-0001: Handle non-UTF-8 paths without a traceback

## Summary
Typical Linux filesystems allow file names that are not valid UTF-8. Taurworks
crashes with a traceback when it prints one, and `create`/`refresh` do not
handle the config writer's refusal of one. Make output safe for such names,
keep output that other programs consume exact, and reject such project names
up front.

## Problem / Context
Python represents each undecodable byte of a file name as a lone surrogate
(`"sub\udcff"`), which cannot be encoded as UTF-8 again.

- Printing. Commands print paths and arguments as they are. Under a UTF-8
  locale `print` raises `UnicodeEncodeError`. Reproduced on macOS:
  `LC_ALL=en_US.UTF-8 taurworks project working-dir set $'sub\xff'` crashes
  while printing its refusal. Only this command was tried.
- Creating a project. Since `WI-CONFIG-ATOMIC-WRITE-0001`, the config writer
  raises `ProjectConfigError` for an unencodable value.
  `_write_initial_project_config` in `src/taurworks/manager.py` does not catch
  it on the write, and neither do `create_project` and `refresh_project`,
  which have already created directories by then. The uncaught error was
  reproduced by calling the function with a faked name. The full command was
  not, because macOS refuses to create such a directory.

Decision recorded here: output that another program consumes emits the
original bytes of such a path. An escaped path there would be a wrong path, and
refusing would make a legitimate project unusable. There are two such outputs:

- `project activate --shell`: the shell helper captures it and passes it to
  `eval`.
- `root` and `working`, with their `project root` and `project working`
  forms: `docs/how-to/activate-projects.md` documents them for command
  substitution, as in `cd "$(tw working ProjectName)"`.

All other output is for reading and escapes the bad bytes instead.

Prior art: no existing work item covers this; the standard library's
`reconfigure(errors=...)` on text streams is sufficient. Demand: backlog entry
"Handle non-UTF-8 paths without a traceback" in `project/design/backlog.md`.

## Scope
Output streams set up in `cli.main`, the stdout of `project activate --shell`,
`root` and `working`, and the name check in legacy `create` and `refresh`.

## Required Changes
1. In `cli.main`, set stdout and stderr to the `backslashreplace` error
   handler, so an unencodable character prints as an escape such as `\udcff`.
   Do nothing when a stream has no `reconfigure` (for example a test double).
2. For `project activate --shell`, and for the successful path output of
   `root`, `working`, `project root` and `project working`
   (`_emit_project_path`), use the `surrogateescape` error handler on stdout
   instead, so the original bytes are written. Their stderr stays on
   `backslashreplace`. For `--shell`, values are already quoted with
   `shlex.quote`; confirm the quoting holds for such values.
3. In `create_project` and `refresh_project`, reject a project name that cannot
   be encoded as UTF-8 before any directory is created: a clear, printable
   message on stderr and a non-zero exit.
4. Check for other places that write to stdout or stderr without `print`
   (for example `sys.stdout.write` in `_handle_shell_command`) and confirm they
   are covered by change 1.
5. Tests: unit tests on all platforms using a surrogate string, for
   human-readable output, the stdout bytes of `--shell`, `root` and `working`,
   and the name check. Add one
   end-to-end test that creates a real non-UTF-8 directory and is skipped where
   the filesystem refuses it (macOS), so it runs on the ubuntu CI job.
6. Mark the backlog entry resolved with a pointer to this work item.

## Non-Goals
- Storing non-UTF-8 paths in the project or global config; they stay refused.
- Changing the config format or the atomic writer.
- Handling non-UTF-8 content inside files that Taurworks reads.
- Changing the shell helper `taurworks-shell.sh`, unless change 2 cannot work
  without it.

## Acceptance Criteria
- No `taurworks` command ends in a `UnicodeEncodeError` traceback because a
  path or argument is not valid UTF-8.
- `project activate --shell` emits the original bytes of such a path, so
  `tw activate` reaches the right directory.
- `root` and `working` print the original bytes of such a path on stdout, so
  command substitution yields the right path.
- `create` and `refresh` with a project name that cannot be encoded exit
  non-zero with a clear error and create no directories.

## Validation
- `./scripts/format --check --diff`
- `./scripts/lint`
- `./scripts/test`
- `./scripts/test-portability`
- `lrh validate`

## Risk Notes
- The shell helper captures `--shell` output with `2>&1`, so stderr text lands
  in the same captured string. An error path must still exit non-zero so the
  helper does not `eval` it.
- Under a non-UTF-8 locale such as `C`, output already prints without a crash;
  the change must not make that case worse.
- A real end-to-end check is possible only on Linux. Local runs on macOS
  exercise the simulated cases only.
- Escaped output is for reading, not for copying back into a command.
- Other commands that print a single path for diagnostics (`config where`,
  `project where`, `dev where`) stay human-readable. If a script is found to
  consume one, treat it like `root` and `working`.
