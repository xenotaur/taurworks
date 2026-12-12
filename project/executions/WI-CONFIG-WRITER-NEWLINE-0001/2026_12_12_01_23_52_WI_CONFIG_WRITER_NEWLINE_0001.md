---
execution_id: 2026_12_12_01_23_52_WI_CONFIG_WRITER_NEWLINE_0001
prompt_id: PROMPT(WI-CONFIG-WRITER-NEWLINE-0001:WI_CONFIG_WRITER_NEWLINE_0001)[2026-12-11T23:46:27+00:00]
work_item: WI-CONFIG-WRITER-NEWLINE-0001
status: landed
rerun_of:
pr: https://github.com/xenotaur/taurworks/pull/124
commit: 6c9ecba97bdbd3ab4cf6d0f3febc6d726325911c
created_at: 2026-12-12T01:23:52+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-CONFIG-WRITER-NEWLINE-0001.md
session_transcript: claude-app:f9407266-89e8-437f-8a64-a4a8cf46d0bf
---

# Summary

Implementation of `WI-CONFIG-WRITER-NEWLINE-0001`, run through
`/lrh-execute` (inline `/lrh-implement`): make the project-config safe
writer escape control characters so strings containing newlines no longer
produce invalid TOML on rewrite.

# Result

- `src/taurworks/project_internals.py`: `_toml_quote` escapes `\b`, `\t`,
  `\n`, `\f`, `\r` and every other U+0000-U+001F character and U+007F as
  `\uXXXX`; non-ASCII is written as-is.
- `tests/project_internals_test.py`: round-trip and exact-output tests.
- `tests/cli_test.py`: `project env set` regression test with a multi-line
  `[activation].message`.
- `docs/reference/configuration.md`: "Hand-editing" warning replaced.
- `project/design/backlog.md`: entry marked resolved.
- PR opened: https://github.com/xenotaur/taurworks/pull/124 (commit `523c702`).
- Pre-PR diff-mode self-review: no blocking findings; one backlog wording
  nit fixed (see the `_SELFREVIEW` record in `AD_HOC`).

# Validation

- `./scripts/format --check --diff`, `./scripts/lint`: clean.
- `./scripts/test`, `./scripts/test-portability`: 407 tests, OK.
- `lrh validate`: 0 errors, 0 warnings.
- Manual: a `"""` multi-line message survives `project env set` and is
  emitted intact by `project activate --shell`.

# Follow-up

- The global-config writer (`src/taurworks/global_config.py`) leaves U+007F
  unescaped; out of scope here, noted in the backlog entry.
- Landing (review, merge, closeout) follows under `/lrh-land`.
