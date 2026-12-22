# Design Backlog

Lightweight list of deferred ideas that are not yet ready for a formal
proposal or work item. Each entry should record what was noted, why it was
deferred, and where it came from so a future reader can act on it without
re-deriving context.

---

## Wire `scripts/audit-side-effects` into CI as an enforced gate

**Noted:** 2026-07-23, during a design discussion following the closeout of
[PR #80](https://github.com/xenotaur/taurworks/pull/80), prompted by
`project/audits/side_effects.md` follow-up recommendation #7.

**Idea:** `scripts/audit-side-effects` (a best-effort, non-destructive
scanner for 13 side-effect-sensitive patterns — `subprocess.run`,
`conda create`/`activate`, `eval`, `export`, `.mkdir(`, `rmtree(`, etc. —
across `src/`, `scripts/`, `tests/`, `README.md`, `project/design/`,
`project/audits/`) could be made an enforced CI gate: fail the build when a
new match appears against a committed baseline/allowlist, forcing an
explicit acknowledgment commit for any new side-effect-sensitive code.

**Status:** Deferred — the scanner's patterns match routinely-legitimate
code throughout this codebase (existing `eval` usage, including `eval`'d
generated export commands, in `taurworks-shell.sh`; existing gated
`conda create` in `manager.py`; plain `.mkdir(`/`write_text(` calls that are
unrelated to safety). A broad diff-against-baseline gate would mostly
manufacture friction on ordinary feature PRs rather than catch a recurring
class of real bugs: the one actual incident this audit ever found (legacy
`refresh`'s default Conda creation — see `project/audits/side_effects.md`'s
"Legacy top-level `taurworks refresh NAME`" command inventory entry,
Assessment) was already fixed by a targeted, specific mechanism
(`--create-env`, `WI-LEGACY-CONDA-GATING-0001`)
rather than a generic scanner, and no other pattern match in this codebase
has ever corresponded to a real bug. Every PR here already goes through a
diff-reading human/AI review protocol (`/lrh-review-response`,
`/lrh-confirm-fixes`); a regex gate doesn't add signal beyond that for a
single-maintainer project. Revisit if either: (a) a second real
side-effect incident occurs that a targeted fix wouldn't have caught but a
broad gate would have, or (b) this project gains outside contributors,
changing the review-coverage assumption this deferral rests on.

**Related:** `scripts/audit-side-effects`; `project/audits/side_effects.md`
follow-up recommendation #7 and its "Audit helper" section; the "General
principle" added to that file's Safety baseline (2026-07-23);
`WI-LEGACY-CONDA-GATING-0001`.

---

## Make legacy `taurworks refresh`/`create` fully metadata-only

**Noted:** 2026-07-23, same discussion as above, prompted by
`project/audits/side_effects.md` follow-up recommendation #1 (full form) and
`WI-LEGACY-CONDA-GATING-0001`'s Open Questions.

**Idea:** `taurworks create NAME` / `taurworks refresh NAME` (and therefore
`tw create`/`tw refresh`) still unconditionally create the workspace root,
project directory, `.taurworks/` metadata directory, and repository
directory (`src/taurworks/manager.py` `create_project`/`refresh_project`).
Conda environment creation is already gated behind `--create-env`
(`WI-LEGACY-CONDA-GATING-0001`); this would extend the same explicit-opt-in
pattern already established by `project init`/`project create
--create-working-dir` to the remaining directory-creation side effects, so
a repair-looking command never scaffolds a project tree without being
asked.

**Status:** Deferred — this is a real, not hypothetical, compatibility
risk: as of 2026-07-23 the maintainer confirmed they haven't yet needed to
exercise plain `taurworks create`/`refresh` for from-scratch project
scaffolding, but expects to need it occasionally (roughly once a month at
most) going forward, and flipping the default without a flag would silently
break that low-frequency but real usage. Not worth an active work item
while usage is this infrequent and the actually-dangerous side effect
(Conda creation) is already gated. Revisit if: (a) from-scratch
`taurworks create`/`refresh` usage becomes more frequent or automated
(e.g. scripted project setup), where an accidental unwanted directory tree
becomes more costly, or (b) this project gains outside contributors
unfamiliar with the current default behavior.

**Related:** `src/taurworks/manager.py` (`create_project`, `refresh_project`,
`_write_initial_project_config`); `project/audits/side_effects.md` follow-up
recommendation #1; `project/work_items/resolved/WI-LEGACY-CONDA-GATING-0001.md`
Open Questions.

---

## Make workspace-root resolution consistent across commands

**Noted:** 2026-11-13, while verifying behavior for the end-user
documentation pass ([PR #122](https://github.com/xenotaur/taurworks/pull/122)).

**Idea:** Commands disagree on which workspace they use. Name lookup
(`tw activate NAME`, `tw projects`, `project list`, `tw root`/`working`)
uses the configured `[workspace].root`, then `$TAURWORKS_WORKSPACE`, then
`~/Workspace` (`manager.workspace_path`). `taurworks project create NAME`
requires a configured root. Legacy top-level `taurworks create`/`refresh`
use the import-time `manager.TAURWORKS_WORKSPACE` constant
(`$TAURWORKS_WORKSPACE`, else `~/Workspace`) and ignore
`taurworks workspace set` entirely, so they can scaffold a project somewhere
`tw activate` then won't look. `taurworks workspace show` never
reports the `$TAURWORKS_WORKSPACE` tier that name lookup actually uses: with
no global config file it reports an existing `~/Workspace` as `inferred`
even when `$TAURWORKS_WORKSPACE` points elsewhere, and once the config file
exists without a `[workspace].root` (after `project register`, say) it
reports `none`/`unconfigured` while name lookup still falls back to
`$TAURWORKS_WORKSPACE` or `~/Workspace`. Candidate fix: route every
Python caller through one resolver and have `workspace show` report the
`$TAURWORKS_WORKSPACE` tier.

**Status:** Deferred — documented as-is in
`docs/reference/configuration.md` ("Which workspace does a command use?")
rather than changed in a docs-only PR. Only bites users whose workspace is
not `~/Workspace`. `tl` is deliberately excluded from any fix: it must not
depend on the `taurworks` executable or its config (`WI-TL-BREAKGLASS-0001`),
so its `$TAURWORKS_WORKSPACE`/`~/Workspace` lookup stays, and the documented
remedy (export `TAURWORKS_WORKSPACE` alongside `workspace set`) remains
necessary for it. Revisit when next touching `manager.py`'s legacy
commands, or on the first report of a project created in the wrong
workspace.

**Related:** `src/taurworks/manager.py` (`TAURWORKS_WORKSPACE`,
`workspace_path`, `create_project`, `refresh_project`);
`src/taurworks/global_config.py` (`gather_workspace_show_diagnostics`);
`src/taurworks/resources/sourceme/aliases.source`;
`docs/reference/configuration.md`; the "Make legacy `taurworks
refresh`/`create` fully metadata-only" entry above.

---

## Stop `taurworks project refresh PATH` creating a missing target directory

**Noted:** 2026-11-13, same documentation pass as above.

**Idea:** `taurworks project refresh PATH` creates `PATH` itself when it
does not exist, then scaffolds `.taurworks/` inside it. A typo in the path
silently produces a new directory tree. This sits awkwardly with the
AGENTS.md rule that a safe/idempotent-sounding command (`refresh`) must not
perform a mutating operation without an explicit flag, and it is
inconsistent with `project init`, which refuses a missing root. Candidate
fix: fail on a missing target and point at `project create`, or require an
explicit opt-in flag.

**Status:** Deferred — distinct from the legacy top-level `taurworks
refresh` entry above; this is the namespaced `project refresh`. Currently
intentional and documented behavior (the old README stated it, and
`docs/how-to/manage-projects.md` now carries a warning), and `project
create` delegates to the same refresh internals, so the fix needs care to
keep `create` working. Low observed harm: the created tree is empty apart
from Taurworks-owned metadata. Revisit alongside the legacy
`refresh`/`create` metadata-only item, since both are the same
"repair-looking command scaffolds a tree" concern.

**Related:** `src/taurworks/project_resolution.py`
(`gather_project_refresh_diagnostics`, `gather_project_create_diagnostics`);
`project/audits/side_effects.md` Safety baseline;
`docs/how-to/manage-projects.md` ("Repair project metadata").

---

## Fix legacy `create`/`refresh` help text claiming a setup script is created

**Noted:** 2026-11-13, same documentation pass as above.

**Idea:** The `--create-env` help for top-level `taurworks create` and
`taurworks refresh` says "directories and the setup script are still
created". No setup script is created: both commands write only
`.taurworks/config.toml` plus the project and working directories. Besides
being inaccurate, it implies `tl NAME` will work on a freshly created
project, and it does not (`tl: no setup script found`). Two possible
resolutions: (a) correct the help text, or (b) actually generate a
`.taurworks/project-setup.source` mirroring the declarative config so new
projects are `tl`-capable out of the box.

**Status:** Deferred — (a) is a two-line fix in `src/taurworks/cli.py` and
can ride along with any PR that touches that file; it was left out of PR
#122 only to keep that PR docs-only. (b) is a design question, not a typo:
a generated script would be a second source of truth that drifts from
`config.toml`, which is exactly the duplication the "retire a migrated
script" guidance warns about. `docs/how-to/use-tl-fallback.md` documents
writing the script by hand in the meantime. Do (a) opportunistically;
revisit (b) only if hand-writing `tl` scripts proves to be a recurring
chore.

**Related:** `src/taurworks/cli.py` (`parser_create`, `parser_refresh`
`--create-env` help); `src/taurworks/manager.py`
(`_write_initial_project_config`); `docs/how-to/use-tl-fallback.md` ("Make a
project work with `tl`"); `WI-TL-BREAKGLASS-0001`.

---

## Quiet the `tw activate` note for projects with no Conda environment

**Noted:** 2026-11-13, same documentation pass as above.

**Idea:** Every `tw activate` of an initialized project without
`[activation.environment]` prints, to stderr, `tw activate: note: Activation
guidance is ready, but no Conda activation environment is configured.
Inspect the command below, or run ...`. For a project that intentionally has
no Conda environment this is permanent noise that reads like a problem, and
"Inspect the command below" is `--print` wording that makes no sense in
`tw activate` output, where no command follows. Candidate fixes: drop the
note from the shell path entirely (keep it in `--print`), show it only with
`--verbose`, or add a per-project way to say "no environment, on purpose".

**Status:** Deferred — cosmetic; activation succeeds and exits 0. The
tutorial and `docs/how-to/activate-projects.md` explain the line so new
users are not alarmed. The right fix depends on a small design choice (is
"no environment" a state worth nudging about at all?), so it was not
changed in a docs-only PR. Revisit on the next change to `_tw_activate` or
to the activation guidance strings.

**Related:** `src/taurworks/resources/shell/taurworks-shell.sh`
(`_tw_activate`, the `environment_configured != True` branch);
`src/taurworks/project_resolution.py` (activation `guidance` text);
`docs/tutorials/getting-started.md`; `docs/how-to/activate-projects.md`.

---

## Have `tw shell refresh` also refresh `tl.source`

**Noted:** 2026-11-13, same documentation pass as above.

**Idea:** `taurworks setup` writes both `taurworks-shell.sh` and
`tl.source`, but `tw shell refresh` regenerates and re-sources only the
former. After an update, a user who follows the documented "reinstall, then
`tw shell refresh`" habit via plain `pipx` (not `scripts/install`, which
re-runs `taurworks setup`) keeps a stale `tl.source` on disk indefinitely.
Candidate fix: have `tw shell refresh` call `taurworks setup` for the file
writes, or add a `taurworks shell print-tl` and refresh both.

**Status:** Deferred — low impact by design: `tl` is feature-frozen
(`WI-INTERIM-TL-PIPX-0001`, `WI-TL-BREAKGLASS-0001`), so its packaged
source rarely changes, and `scripts/install` already refreshes it. Any fix
must not make `tl` depend on `tw` or on the installed package at use time;
refreshing its file from `tw` is fine, sourcing or delegating is not.
`docs/how-to/install-and-update.md` states the current behavior. Revisit if
`aliases.source` ever changes in a way users need promptly.

**Related:** `src/taurworks/resources/shell/taurworks-shell.sh`
(`_tw_shell_refresh`); `src/taurworks/setup_command.py`
(`gather_setup_diagnostics`); `project/design/shell_helper_refresh.md`;
`docs/how-to/install-and-update.md` ("Update").

---

## Project-config writer corrupts strings containing newlines

**Noted:** 2026-11-23, found by the second independent review pass on
[PR #122](https://github.com/xenotaur/taurworks/pull/122) and reproduced
there.

**Idea:** `_toml_quote` in `src/taurworks/project_internals.py` escapes only
`\` and `"`. When a command rewrites a project's `.taurworks/config.toml`
(`project env set`, `project working-dir set`, `project init`, `legacy
migrate --apply`), any string value containing a newline or other control
character — a hand-edited `[activation] message = "line1\nline2"`, or a
`"""` multi-line string — is written back with a raw line break inside a
basic string. The command reports `ok: True` and exits 0, but the file is
now invalid TOML: every later read fails, and `tw activate` stops working
for that project until the file is repaired by hand. Candidate fix: escape
control characters per the TOML spec in `_toml_quote` (`\n`, `\t`, `\r`,
`\uXXXX`), with a round-trip test; or, more conservatively, reject such
values the way arrays and floats already are (`unsupported config value
type for safe writer`), which at least fails without touching the file.

**Status:** Resolved by `WI-CONFIG-WRITER-NEWLINE-0001`, which took the
first candidate fix: `_toml_quote` now escapes `\b`, `\t`, `\n`, `\f`, `\r`
and every other control character (`\uXXXX`), so such values round-trip
through a rewrite as single-line escaped strings, with round-trip tests in
`tests/project_internals_test.py` and a `project env set` regression test in
`tests/cli_test.py`. The "Hand-editing" warning in
`docs/reference/configuration.md` was replaced with a note that multi-line
strings keep their value but are rewritten on one line. The global-config
writer in `src/taurworks/global_config.py` already escapes newlines and the
other C0 control characters (it quotes with `json.dumps`) and was left
unchanged; it does not escape U+007F (DEL), which TOML also forbids raw — a
much narrower gap, reachable only through a value such as a path containing
DEL, and not addressed here.

**Related:** `src/taurworks/project_internals.py` (`_toml_quote`,
`_toml_scalar`, `write_project_config`); `docs/reference/configuration.md`
("Hand-editing"); `docs/tutorials/getting-started.md` (step 6).

---

## Make `projects --details` check the configured Conda environment

**Noted:** 2026-12-12, observed while writing the end-user documentation in
[PR #122](https://github.com/xenotaur/taurworks/pull/122) and recorded
after the closeout of
[PR #124](https://github.com/xenotaur/taurworks/pull/124).

**Idea:** `list_projects` in `src/taurworks/manager.py` computes the
"Conda Env Exists" line of `taurworks projects --details` (and
`tw projects --details`) as `project["name"] in conda_envs` — it asks
whether a Conda environment with the *project's own name* exists. It never
reads the environment the project actually configures in
`[activation.environment]` (set by `project env set`). A project whose
environment is named differently from the project is reported as
`✘ (missing)` even when its configured environment exists, and a project
with no configured environment is reported as `✔` whenever an unrelated
environment happens to share its name. The line also labels an existing
environment `active`, which reads as "currently activated" although it
only means "exists". Candidate fix: resolve the configured environment
name from the project config, report that name and whether it exists, show
"none configured" when there is none, and replace `active`/`missing` with
`exists`/`missing`.

**Status:** Resolved by `WI-PROJECTS-DETAILS-ENV-0001`. The detail listing
now prints a `Conda Env` line built from the project's
`[activation.environment]`: `NAME (exists)` or `NAME (missing)`,
`none configured`, or `invalid config (...)`. `conda env list` is run only
when a listed project configures an environment, and the `active` label is
gone. A legacy project whose environment is named after the project now
shows `none configured` until one is set with `project env set`.

**Related:** `src/taurworks/manager.py` (`list_projects`,
`get_conda_environments`); `src/taurworks/cli.py` (`projects --details`);
`docs/reference/cli.md` (`taurworks projects`);
`docs/how-to/manage-projects.md`.

---

## Global-config writer leaves U+007F (DEL) unescaped

**Noted:** 2026-12-12, found by the independent pre-PR review of
[PR #124](https://github.com/xenotaur/taurworks/pull/124)
(`WI-CONFIG-WRITER-NEWLINE-0001`) and reproduced there.

**Idea:** `_toml_quote` in `src/taurworks/global_config.py` quotes strings
with `json.dumps(value, ensure_ascii=False)`. That escapes U+0000–U+001F
but writes U+007F (DEL) raw, and TOML forbids a raw DEL inside a basic
string: `tomllib.loads` rejects the result with `Illegal character`. The
values it quotes are the workspace root, registered project roots, and
trusted-script paths and digests. The effect differs by writer:

- The format-preserving writers that set the workspace root, a project
  root or a trust record re-parse the updated text with `tomllib.loads`
  *before* writing. A DEL-containing path is therefore rejected: the
  writer raises a TOML parse error and the existing config is left
  unchanged. Nothing is corrupted, but a legal path cannot be recorded and
  the error does not explain why.
- `write_config`, which regenerates the whole file, does not re-parse its
  output, so it would persist the invalid line. No command in
  `src/taurworks/` currently calls it.

Candidate fix: give the global writer the same escaping the project-config
writer now has (share one helper), or escape U+007F after `json.dumps`,
with a round-trip test.

**Status:** Deferred — a much narrower relative of the project-config bug
resolved by `WI-CONFIG-WRITER-NEWLINE-0001`, which explicitly left the
global writer out of scope. Reachable only through a filesystem path that
contains a DEL character, which is legal but vanishingly rare; no such
path has been observed, and on the paths commands actually use the result
is a refused update rather than a damaged file. Act on it if the two
`_toml_quote` helpers are ever consolidated, or if a report of a rejected
or unparseable global config appears.

**Related:** `src/taurworks/global_config.py` (`_toml_quote`, `write_config`,
`_set_workspace_root_in_toml` and the project-root and trust-record
writers); `src/taurworks/project_internals.py` (`_toml_quote`,
`_toml_escape_char`); the resolved entry "Project-config writer corrupts
strings containing newlines" above.

---

## Distinguish "Conda unavailable" from "environment missing"

**Noted:** 2026-12-14, found by the independent pre-PR review of
[PR #127](https://github.com/xenotaur/taurworks/pull/127)
(`WI-PROJECTS-DETAILS-ENV-0001`) and reproduced there.

**Idea:** `get_conda_environments` in `src/taurworks/manager.py` returns an
empty set both when Conda has no environments and when `conda env list`
could not be run at all (not on `PATH`, a non-zero exit, or a timeout); in
the failure case it prints a `Warning: Could not fetch Conda environments`
line first. Callers cannot tell the two apart, so
`taurworks projects --details` prints `NAME (missing)` for every configured
environment when the truthful answer is "unknown". The same helper backs
the existence check in `create_conda_environment`, which therefore treats
an unreachable Conda as "environment does not exist yet". Candidate fix:
have the helper signal failure (return `None`, or raise a dedicated error
that callers catch), show `NAME (unknown: conda unavailable)` in the
listing, and decide explicitly what the create path should do.

**Status:** Resolved by `WI-CONDA-UNAVAILABLE-0001`. `get_conda_environments`
now raises `CondaUnavailableError` when `conda env list` cannot be run, fails,
or times out, so an empty set always means Conda answered. The detail listing
prints one warning and shows `NAME (unknown: conda unavailable)`.
`taurworks refresh --create-env` prints an error and exits non-zero without
running any `conda create` command; its existence check waits up to 30
seconds, not the listing's 2. `taurworks create` was not changed: it
runs `conda create` through its own inline code and never called this helper.

**Related:** `src/taurworks/manager.py` (`get_conda_environments`,
`describe_conda_environment`, `list_projects`, `create_conda_environment`);
`docs/reference/cli.md` (`taurworks projects`).

---

## Write the project config atomically

**Noted:** 2026-12-14, from a nit in the independent pre-PR review of
[PR #124](https://github.com/xenotaur/taurworks/pull/124)
(`WI-CONFIG-WRITER-NEWLINE-0001`); reproduced again when this entry was
written.

**Idea:** `write_project_config` in `src/taurworks/project_internals.py`
writes with `config_path.write_text(...)`, which truncates the existing
`.taurworks/config.toml` before the new content is encoded and written. If
anything fails after the truncation, the project is left with an empty or
partial config. One reproducible trigger is a string containing a lone
surrogate (for example `"x\ud800"`): `write_text` raises
`UnicodeEncodeError` and the file is left at 0 bytes. Such a string can
come from a directory name that is not valid UTF-8 (see Status). An
interrupted process or a full disk at the wrong moment would have the same
effect.
Candidate fix: build and encode the full text first, write it to a
temporary file in the same directory, then `os.replace` it over the
config, so a failed write leaves the previous file intact. The
format-preserving global-config writers use the same `write_text` pattern
and could share the helper.

**Status:** Resolved by `WI-CONFIG-ATOMIC-WRITE-0001`. The global config was
affected too: its preserving writers re-parse with `tomllib.loads`, which
accepts a lone surrogate in a `str`, and then truncated the file in the same
way. Every project and global config write now goes through
`src/taurworks/atomic_write.py`, which encodes the text first, writes it to a
temporary file in the same directory and renames it into place. A value that
cannot be encoded as UTF-8 is refused with `ProjectConfigError` or
`GlobalConfigError` before anything is written. Non-UTF-8 directory names
therefore still cannot be stored, and a command can still fail while printing
one.

**Related:** `src/taurworks/project_internals.py` (`write_project_config`,
`set_working_dir`, `relative_working_dir`);
`src/taurworks/global_config.py` (the preserving writers and
`write_config`); the resolved entry "Project-config writer corrupts strings
containing newlines" above.

---

## Handle non-UTF-8 paths without a traceback

**Noted:** 2026-12-16, left open by
[PR #130](https://github.com/xenotaur/taurworks/pull/130)
(`WI-CONFIG-ATOMIC-WRITE-0001`), which made such paths safe for the config
files but did not stop the commands from crashing.

**Idea:** Typical Linux filesystems allow file names that are not valid
UTF-8. Python represents each undecodable byte as a lone surrogate
(`"sub\udcff"`), which cannot be encoded as UTF-8 again. Two crashes remain:

- *Printing.* Commands print paths and user input as they are. Under a UTF-8
  locale, `print` raises `UnicodeEncodeError`, so the user gets a traceback
  instead of the result or the error message. Reproduced on macOS:
  `LC_ALL=en_US.UTF-8 taurworks project working-dir set $'sub\xff'` crashes
  while printing its refusal. Under `LC_ALL=C` the same command prints
  normally. Any command that prints such a path is likely affected; only
  this one was tried.
- *Creating a project.* `_write_initial_project_config` in
  `src/taurworks/manager.py` does not catch the `ProjectConfigError` now
  raised for an unencodable value, and neither do its callers,
  `create_project` and `refresh_project`. By then the project and repository
  directories already exist, so they are left behind without a config. The
  uncaught error was reproduced by calling the function with a faked name.
  The full command was not, because macOS refuses to create the directory
  and `create` stops earlier with an uncaught `OSError`.

Candidate fix: for human-readable output, set the `backslashreplace` error
handler on stdout and stderr in `cli.main`. `--shell` output needs separate
care, because the shell evaluates it: an escaped path there would be a wrong
path, so it should keep the original bytes or refuse. For `create`, reject an
unencodable project name before creating any directory.

**Status:** Resolved by `WI-NON-UTF8-PATHS-0001`. `cli.main` sets a `strict`
stdout or stderr to `backslashreplace`, so such a character prints as an
escape (`\udcff`) instead of raising. A stream that already tolerates it, as
under the C locale, is left alone. Output that another program consumes keeps the
original bytes (`surrogateescape`): `project activate --shell`, and `root`
and `working` with their `project` forms. Legacy `create` and `refresh` reject
a project name that is not valid UTF-8 before creating any directory. The
end-to-end tests need a filesystem that accepts such a name, so they run on
Linux and are skipped on macOS.

**Related:** `src/taurworks/cli.py` (`main`); `src/taurworks/manager.py`
(`create_project`, `refresh_project`, `_write_initial_project_config`);
`src/taurworks/atomic_write.py`; the resolved entry "Write the project config
atomically" above.
