import argparse
import os
import pathlib
import sys

from taurworks import dev
from taurworks import environments
from taurworks import global_config
from taurworks import legacy
from taurworks import manager
from taurworks import project_registry
from taurworks import project_resolution
from taurworks import setup_command
from taurworks import shell_resources


def _env_flag_truthy(value):
    """Interpret an environment variable value as a boolean flag.

    Empty/unset/whitespace-only, "0", "false", and "no" (case-insensitive)
    are falsy; any other non-empty value is truthy.
    """
    if value is None:
        return False
    stripped = value.strip().lower()
    return stripped not in ("", "0", "false", "no")


def _debug_enabled(args):
    """Resolve the effective --debug/$TAURWORKS_DEBUG state.

    --debug always wins when passed, since argparse's store_true gives no
    way to distinguish "not passed" from an explicit "off"; TAURWORKS_DEBUG
    is only consulted as a fallback when --debug was not passed.
    """
    if getattr(args, "debug", False):
        return True
    return _env_flag_truthy(os.environ.get("TAURWORKS_DEBUG"))


def _handle_config_command(args):
    """Handle `taurworks config ...` commands."""
    if args.config_command == "where":
        diagnostics = global_config.gather_config_where_diagnostics()
        print(global_config.format_config_where_output(diagnostics))
        return

    if args.config_command == "legacy-sourcing":
        if args.legacy_sourcing_command == "show":
            diagnostics = global_config.gather_config_legacy_sourcing_show_diagnostics()
            print(global_config.format_config_legacy_sourcing_show_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return
        if args.legacy_sourcing_command == "enable":
            diagnostics = global_config.gather_config_legacy_sourcing_set_diagnostics(
                True
            )
            print(global_config.format_config_legacy_sourcing_set_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return
        if args.legacy_sourcing_command == "disable":
            diagnostics = global_config.gather_config_legacy_sourcing_set_diagnostics(
                False
            )
            print(global_config.format_config_legacy_sourcing_set_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return

    args.config_parser.print_help()


def _handle_workspace_command(args):
    """Handle `taurworks workspace ...` commands."""
    if args.workspace_command == "show":
        diagnostics = global_config.gather_workspace_show_diagnostics()
        print(global_config.format_workspace_show_output(diagnostics))
        return

    if args.workspace_command == "set":
        diagnostics = global_config.gather_workspace_set_diagnostics(args.path)
        print(global_config.format_workspace_set_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return

    args.workspace_parser.print_help()


def _emit_project_path(path_or_name: str, path_kind: str, command_name: str) -> None:
    """Emit one resolved project path to stdout or diagnostics to stderr."""
    diagnostics = project_resolution.gather_project_path_diagnostics(
        path_or_name,
        path_kind,
    )
    if diagnostics["ok"]:
        print(diagnostics["path"])
        return

    print(
        project_resolution.format_project_path_error(diagnostics, command_name),
        file=sys.stderr,
    )
    raise SystemExit(1)


def _handle_project_command(args):
    """Handle scaffolded `taurworks project ...` commands."""
    if args.project_command == "root":
        _emit_project_path(args.path_or_name, "root", "taurworks project root")
        return

    if args.project_command == "working":
        _emit_project_path(args.path_or_name, "working", "taurworks project working")
        return

    if args.project_command == "where":
        diagnostics = project_resolution.gather_project_where_diagnostics()
        print(project_resolution.format_project_where_output(diagnostics))
        if diagnostics.get("discovery_ambiguous"):
            raise SystemExit(1)
        return

    if args.project_command == "list":
        diagnostics = project_resolution.gather_project_list_diagnostics()
        print(project_resolution.format_project_list_output(diagnostics))
        return

    if args.project_command == "register":
        diagnostics = project_registry.gather_project_register_diagnostics(
            args.name,
            args.path,
            force=args.force,
            allow_missing=args.allow_missing,
        )
        print(project_registry.format_project_register_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return

    if args.project_command == "unregister":
        diagnostics = project_registry.gather_project_unregister_diagnostics(args.name)
        print(project_registry.format_project_unregister_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return

    if args.project_command == "registry":
        if args.registry_command == "list":
            diagnostics = project_registry.gather_project_registry_list_diagnostics()
            print(project_registry.format_project_registry_list_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return

    if args.project_command == "refresh":
        diagnostics = project_resolution.gather_project_refresh_diagnostics(
            args.path_or_name
        )
        print(project_resolution.format_project_refresh_output(diagnostics))
        return
    if args.project_command == "init":
        diagnostics = project_resolution.gather_project_init_diagnostics(
            args.path_or_name,
            args.working_dir,
            create_working_dir=args.create_working_dir,
            env=args.env,
        )
        print(project_resolution.format_project_init_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return
    if args.project_command == "working-dir":
        if args.working_dir_command == "show":
            diagnostics = (
                project_resolution.gather_project_working_dir_show_diagnostics(
                    args.path_or_name
                )
            )
            print(
                project_resolution.format_project_working_dir_show_output(diagnostics)
            )
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return
        if args.working_dir_command == "set":
            diagnostics = project_resolution.gather_project_working_dir_set_diagnostics(
                args.dir
            )
            print(project_resolution.format_project_working_dir_set_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return
    if args.project_command == "env":
        if args.env_command == "show":
            diagnostics = project_resolution.gather_project_env_show_diagnostics(
                args.path_or_name
            )
            print(project_resolution.format_project_env_show_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return
        if args.env_command == "set":
            diagnostics = project_resolution.gather_project_env_set_diagnostics(
                args.env_name,
                args.path_or_name,
            )
            print(project_resolution.format_project_env_set_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return
    if args.project_command == "trust":
        if args.trust_command == "set":
            diagnostics = project_resolution.gather_project_trust_set_diagnostics(
                args.path_or_name
            )
            print(project_resolution.format_project_trust_set_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return
        if args.trust_command == "unset":
            diagnostics = project_resolution.gather_project_trust_unset_diagnostics(
                args.path_or_name
            )
            print(project_resolution.format_project_trust_unset_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return
        if args.trust_command == "list":
            diagnostics = project_resolution.gather_project_trust_list_diagnostics()
            print(project_resolution.format_project_trust_list_output(diagnostics))
            if not diagnostics["ok"]:
                raise SystemExit(1)
            return
    if args.project_command == "create":
        diagnostics = project_resolution.gather_project_create_diagnostics(
            args.path_or_name,
            args.working_dir,
            create_working_dir=args.create_working_dir,
            nested=args.nested,
            local=args.local,
            explicit_path=args.path,
            env=args.env,
        )
        print(project_resolution.format_project_create_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return
    if args.project_command == "activate":
        diagnostics = project_resolution.gather_project_activate_print_diagnostics(
            args.path_or_name
        )
        if args.shell:
            print(project_resolution.format_project_activate_shell_output(diagnostics))
        else:
            print(project_resolution.format_project_activate_print_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return

    args.project_parser.print_help()


def _handle_dev_command(args):
    """Handle minimal read-only `taurworks dev ...` commands."""
    if args.dev_command == "where":
        diagnostics = dev.gather_dev_where_diagnostics()
        print(dev.format_dev_where_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return

    if args.dev_command == "status":
        diagnostics = dev.gather_dev_status_diagnostics()
        print(dev.format_dev_status_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return

    if args.dev_command in dev.DEV_V1_COMMANDS:
        resolution = dev.resolve_dev_command(args.dev_command)
        if not resolution.resolved:
            print(resolution.detail, file=sys.stderr)
            raise SystemExit(1)
        try:
            exit_code = dev.execute_dev_command(resolution)
        except (OSError, environments.EnvironmentError) as error:
            print(
                f"taurworks dev {args.dev_command}: failed to run "
                f"{resolution.argv[0]}: {error}",
                file=sys.stderr,
            )
            raise SystemExit(1) from error
        raise SystemExit(exit_code)

    args.dev_parser.print_help()


def _handle_environment_command(args):
    """Run provider lifecycle operations from the host control plane."""
    if args.environment_command in {"prepare", "enter"}:
        try:
            context = project_resolution.resolve_project_environment_context(
                args.path_or_name
            )
            provider = environments.provider_for(context.environment)
            if context.environment.type != "devcontainer":
                raise environments.EnvironmentError(
                    "interactive provider entry is only used for Dev Container "
                    "projects; use sourced `tw activate` for host or Conda projects"
                )
            if args.environment_command == "prepare":
                provider.prepare(context)
                return
            entry_marker = (
                pathlib.Path(args.entry_marker) if args.entry_marker else None
            )
            raise SystemExit(provider.enter(context, entry_marker=entry_marker))
        except environments.EnvironmentError as error:
            print(
                f"taurworks environment {args.environment_command}: {error}",
                file=sys.stderr,
            )
            failure_code = 125 if args.environment_command == "enter" else 1
            raise SystemExit(failure_code) from error

    args.environment_parser.print_help()


def _handle_legacy_command(args):
    """Handle `taurworks legacy ...` commands."""
    if args.legacy_command == "inspect":
        diagnostics = legacy.gather_legacy_inspect_diagnostics(args.path_or_name)
        print(legacy.format_legacy_inspect_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return

    if args.legacy_command == "migrate":
        diagnostics = legacy.gather_legacy_migrate_diagnostics(
            args.path_or_name, apply=args.apply
        )
        print(legacy.format_legacy_migrate_output(diagnostics))
        if not diagnostics["ok"]:
            raise SystemExit(1)
        return

    args.legacy_parser.print_help()


def _handle_shell_command(args):
    """Handle `taurworks shell ...` commands."""
    if args.shell_command == "print":
        try:
            sys.stdout.write(shell_resources.read_shell_helper_text())
        except shell_resources.ShellHelperResourceError as exc:
            print(f"taurworks shell print: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        return

    args.shell_parser.print_help()


def _normalize_help_alias(argv):
    """Map `taurworks help` forms to argparse help flags."""
    if argv and argv[0] == "help":
        if len(argv) == 1:
            return ["--help"]
        return [*argv[1:], "--help"]
    return argv


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    argv = _normalize_help_alias(argv)

    parser = argparse.ArgumentParser(
        prog="taurworks", description="Manage taurworks projects."
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help=(
            "Show verbose step-by-step narration for `create`/`refresh` "
            "(also honored via $TAURWORKS_DEBUG; --debug takes precedence "
            "when both are set)."
        ),
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # List projects
    parser_list = subparsers.add_parser(
        "projects", help="List available project environments."
    )
    parser_list.add_argument(
        "-l",
        "--details",
        action="store_true",
        help="Show detailed project information.",
    )

    # Create a project
    parser_create = subparsers.add_parser(
        "create",
        help="Create a new project.",
        description=(
            "Create a new project. Conda environment creation is opt-in via "
            "--create-env; by default no Conda environment is created."
        ),
    )
    parser_create.add_argument(
        "project_name", type=str, help="Name of the project to create."
    )
    parser_create.add_argument(
        "--python",
        type=str,
        default="3.11",
        help="Specify Python version (default: 3.11).",
    )
    parser_create.add_argument(
        "--packages", type=str, help="Comma-separated list of additional packages."
    )
    parser_create.add_argument(
        "--file", type=str, help="Path to a Conda environment YAML file."
    )
    parser_create.add_argument(
        "--create-env",
        action="store_true",
        help=(
            "Create a Conda environment for the project (opt-in; by default "
            "only Conda environment creation is skipped — directories and "
            "the setup script are still created)."
        ),
    )

    # Refresh a project
    parser_refresh = subparsers.add_parser(
        "refresh",
        help="Ensure a project is correctly set up.",
        description=(
            "Ensure a project is correctly set up. Conda environment creation "
            "is opt-in via --create-env; by default no Conda environment is "
            "created."
        ),
    )
    parser_refresh.add_argument(
        "project_name", type=str, help="Name of the project to refresh."
    )
    parser_refresh.add_argument(
        "--python",
        type=str,
        default="3.11",
        help="Specify Python version (default: 3.11).",
    )
    parser_refresh.add_argument(
        "--packages", type=str, help="Comma-separated list of additional packages."
    )
    parser_refresh.add_argument(
        "--file", type=str, help="Path to a Conda environment YAML file."
    )
    parser_refresh.add_argument(
        "--create-env",
        action="store_true",
        help=(
            "Create a Conda environment for the project (opt-in; by default "
            "only Conda environment creation is skipped — directories and "
            "the setup script are still created)."
        ),
    )

    # Activate a project
    parser_activate = subparsers.add_parser(
        "activate", help="Activate an existing project."
    )
    parser_activate.add_argument(
        "project_name", type=str, help="Name of the project to activate."
    )

    parser_root = subparsers.add_parser(
        "root",
        help="Print a project's registered root directory for shell composition.",
        description=(
            "Resolve PROJECT by name or path and print exactly one absolute "
            "project root path to stdout. Diagnostics are written to stderr on failure."
        ),
    )
    parser_root.add_argument(
        "path_or_name", metavar="PROJECT", help="Project name or path."
    )

    parser_working = subparsers.add_parser(
        "working",
        help="Print a project's preferred working directory for shell composition.",
        description=(
            "Resolve PROJECT by name or path and print exactly one absolute "
            "preferred working directory path to stdout. Diagnostics are written to stderr on failure."
        ),
    )
    parser_working.add_argument(
        "path_or_name",
        metavar="PROJECT",
        help="Project name or path.",
    )

    subparsers.add_parser(
        "setup",
        help="Idempotently install/refresh the tw and tl shell helpers.",
        description=(
            "Write the packaged shell helper and tl source file to their "
            "resolved locations (TAURWORKS_SHELL_HELPER_PATH, then a valid "
            "absolute XDG_CONFIG_HOME, then ~/.config as fallback), print "
            "the source lines to add to a shell startup file, and report a "
            "truth-first created/updated/unchanged summary. Never edits "
            "shell startup files itself; safe to re-run."
        ),
    )

    # `config` namespace
    parser_config = subparsers.add_parser(
        "config",
        help="User-global Taurworks configuration commands.",
        description=(
            "Inspect user-global Taurworks configuration. Read-only commands do "
            "not create config files."
        ),
    )
    config_subparsers = parser_config.add_subparsers(
        dest="config_command",
        required=False,
    )
    parser_config_where = config_subparsers.add_parser(
        "where",
        help="Show the resolved global config path (read-only).",
        description=(
            "Report the XDG-style global config path, whether it exists, and "
            "that no mutation is performed."
        ),
    )
    parser_config_where.set_defaults(config_parser=parser_config)

    parser_config_legacy_sourcing = config_subparsers.add_parser(
        "legacy-sourcing",
        help="Show or set the Tier 1 legacy-sourcing switch.",
        description=(
            "Control whether `tw activate` may ever source a legacy "
            "Admin/project-setup.source script. Off by default; while off, "
            "no prompting or sourcing occurs regardless of per-project trust "
            "records (see `taurworks project trust ...`)."
        ),
    )
    legacy_sourcing_subparsers = parser_config_legacy_sourcing.add_subparsers(
        dest="legacy_sourcing_command",
        required=True,
    )
    parser_config_legacy_sourcing_show = legacy_sourcing_subparsers.add_parser(
        "show",
        help="Show whether legacy sourcing is enabled (read-only).",
    )
    parser_config_legacy_sourcing_show.set_defaults(config_parser=parser_config)
    parser_config_legacy_sourcing_enable = legacy_sourcing_subparsers.add_parser(
        "enable",
        help="Enable legacy sourcing (Tier 1). Sourcing still requires per-project trust.",
    )
    parser_config_legacy_sourcing_enable.set_defaults(config_parser=parser_config)
    parser_config_legacy_sourcing_disable = legacy_sourcing_subparsers.add_parser(
        "disable",
        help="Disable legacy sourcing (Tier 1); restores cd-only fallback behavior.",
    )
    parser_config_legacy_sourcing_disable.set_defaults(config_parser=parser_config)
    parser_config_legacy_sourcing.set_defaults(config_parser=parser_config)
    parser_config.set_defaults(config_parser=parser_config)

    # `workspace` namespace
    parser_workspace = subparsers.add_parser(
        "workspace",
        help="User-global workspace root commands.",
        description=(
            "Show or set the user-global workspace root in the Taurworks "
            "XDG-style global config."
        ),
    )
    workspace_subparsers = parser_workspace.add_subparsers(
        dest="workspace_command",
        required=False,
    )
    parser_workspace_show = workspace_subparsers.add_parser(
        "show",
        help="Show configured or inferred workspace root (read-only).",
        description=(
            "Read global config if present and display a configured workspace "
            "root, or a clearly labeled inferred ~/Workspace when available."
        ),
    )
    parser_workspace_show.set_defaults(workspace_parser=parser_workspace)
    parser_workspace_set = workspace_subparsers.add_parser(
        "set",
        help="Set the configured workspace root in global config.",
        description=(
            "Write the workspace root to the XDG-style global config. The path "
            "must already be an existing directory."
        ),
    )
    parser_workspace_set.add_argument(
        "path",
        help="Existing workspace directory to store as [workspace].root.",
    )
    parser_workspace_set.set_defaults(workspace_parser=parser_workspace)
    parser_workspace.set_defaults(workspace_parser=parser_workspace)

    # `project` namespace
    parser_project = subparsers.add_parser(
        "project",
        help="Project discovery and safe lifecycle commands.",
        description=(
            "Project namespace for implemented discovery diagnostics and safe "
            "metadata lifecycle commands."
        ),
    )
    project_subparsers = parser_project.add_subparsers(
        dest="project_command",
        required=False,
    )

    parser_project_root = project_subparsers.add_parser(
        "root",
        help="Print a project's registered root directory.",
        description=(
            "Resolve PROJECT by name or path and print exactly one absolute "
            "project root path to stdout for shell composition. Diagnostics are written to stderr "
            "on failure."
        ),
    )
    parser_project_root.add_argument(
        "path_or_name",
        metavar="PROJECT",
        help="Project name or path.",
    )
    parser_project_root.set_defaults(project_parser=parser_project)

    parser_project_working = project_subparsers.add_parser(
        "working",
        help="Print a project's preferred working directory.",
        description=(
            "Resolve PROJECT by name or path and print exactly one absolute "
            "preferred working directory path to stdout for shell composition. Diagnostics are "
            "written to stderr on failure."
        ),
    )
    parser_project_working.add_argument(
        "path_or_name",
        metavar="PROJECT",
        help="Project name or path.",
    )
    parser_project_working.set_defaults(project_parser=parser_project)

    parser_project_where = project_subparsers.add_parser(
        "where",
        help="Show project/config/discovery resolution diagnostics (read-only).",
        description=(
            "Report current project/config/discovery resolution in a read-only "
            "diagnostic format."
        ),
    )
    parser_project_where.set_defaults(project_parser=parser_project)

    parser_project_list = project_subparsers.add_parser(
        "list",
        help="List discoverable Taurworks projects (read-only).",
        description=("List discoverable Taurworks projects in a read-only way."),
    )
    parser_project_list.set_defaults(project_parser=parser_project)

    parser_project_register = project_subparsers.add_parser(
        "register",
        help="Register an existing project root in global config.",
        description=(
            "Register a project by name under the XDG-style global [projects] "
            "registry. Registration does not modify project-local files."
        ),
    )
    parser_project_register.add_argument(
        "name",
        help="Registry name to store under [projects.NAME].",
    )
    parser_project_register.add_argument(
        "path",
        help="Project root path to normalize and store.",
    )
    parser_project_register.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing registry entry with the same name.",
    )
    parser_project_register.add_argument(
        "--allow-missing",
        action="store_true",
        help=(
            "Allow registering a path that does not currently exist. Existing "
            "paths must still be directories."
        ),
    )
    parser_project_register.set_defaults(project_parser=parser_project)

    parser_project_unregister = project_subparsers.add_parser(
        "unregister",
        help="Remove a project from the global registry without deleting files.",
        description=(
            "Remove a [projects.NAME] entry from global config. This command "
            "does not delete project-local files or metadata."
        ),
    )
    parser_project_unregister.add_argument(
        "name",
        help="Registry name to remove from global config.",
    )
    parser_project_unregister.set_defaults(project_parser=parser_project)

    parser_project_registry = project_subparsers.add_parser(
        "registry",
        help="Inspect the global project registry.",
        description=(
            "Inspect globally registered projects without mutating config or "
            "project-local files."
        ),
    )
    registry_subparsers = parser_project_registry.add_subparsers(
        dest="registry_command",
        required=True,
    )
    parser_project_registry_list = registry_subparsers.add_parser(
        "list",
        help="List registered projects with path/config existence and collisions.",
        description=(
            "List [projects.NAME] entries from global config, including root "
            "paths, existence flags, project-local config flags, and visible "
            "workspace child name collisions."
        ),
    )
    parser_project_registry_list.set_defaults(project_parser=parser_project)

    parser_project_refresh = project_subparsers.add_parser(
        "refresh",
        help=(
            "Safely create missing Taurworks project scaffolding "
            "without overwriting existing files."
        ),
        description=(
            "Repair/initialize minimal Taurworks-owned metadata in a safe, "
            "idempotent way."
        ),
    )
    parser_project_refresh.add_argument(
        "path_or_name",
        nargs="?",
        help=(
            "Optional project path or name. Defaults to current working "
            "directory when omitted."
        ),
    )
    parser_project_refresh.set_defaults(project_parser=parser_project)

    parser_project_init = project_subparsers.add_parser(
        "init",
        help=("Initialize an existing/current directory as a Taurworks project root."),
        description=(
            "Initialize an existing/current directory with safe, idempotent "
            "Taurworks metadata. Missing project roots are not created; use "
            "project create for new roots. --local/--path are create-only "
            "and do not apply to init."
        ),
    )
    parser_project_init.add_argument(
        "path_or_name",
        nargs="?",
        help=(
            "Optional existing project root path. Defaults to current working "
            "directory when omitted."
        ),
    )
    parser_project_init.add_argument(
        "--working-dir",
        help=(
            "Optional project-root-relative default working directory to record. "
            "The directory must already exist unless --create-working-dir is supplied."
        ),
    )
    parser_project_init.add_argument(
        "--create-working-dir",
        action="store_true",
        help=(
            "Create a missing --working-dir directory after validating that it "
            "is a plain project-root-relative path (no absolute path or '..'). "
            "A symlinked path component may point outside the project root, "
            "but a dangling or looping symlink is rejected, never created through."
        ),
    )
    parser_project_init.add_argument(
        "--env",
        help=(
            "Optional Conda environment name to record as "
            "[activation.environment] type=conda for this project."
        ),
    )
    parser_project_init.set_defaults(project_parser=parser_project)

    parser_project_working_dir = project_subparsers.add_parser(
        "working-dir",
        help="Show or set the project default working directory metadata.",
        description=(
            "Read or update project-local paths.working_dir metadata. The "
            "working directory is stored relative to the project root."
        ),
    )
    working_dir_subparsers = parser_project_working_dir.add_subparsers(
        dest="working_dir_command",
        required=True,
    )

    parser_project_working_dir_show = working_dir_subparsers.add_parser(
        "show",
        help="Show the configured project working directory.",
        description=(
            "Resolve the current Taurworks project root and show configured "
            "paths.working_dir metadata when present."
        ),
    )
    parser_project_working_dir_show.add_argument(
        "path_or_name",
        nargs="?",
        help=(
            "Optional project path or name. Defaults to the current project "
            "when run inside Taurworks metadata."
        ),
    )
    parser_project_working_dir_show.set_defaults(project_parser=parser_project)

    parser_project_working_dir_set = working_dir_subparsers.add_parser(
        "set",
        help="Set the configured project working directory.",
        description=(
            "Set paths.working_dir to an existing directory inside the project "
            "root. DIR is resolved from the current directory and stored "
            "relative to the project root. When DIR is omitted, the current "
            "directory is used."
        ),
    )
    parser_project_working_dir_set.add_argument(
        "dir",
        nargs="?",
        help="Optional existing directory to store relative to the project root.",
    )
    parser_project_working_dir_set.set_defaults(project_parser=parser_project)

    parser_project_env = project_subparsers.add_parser(
        "env",
        help="Show or set the project Conda activation environment metadata.",
        description=(
            "Read or update project-local [activation.environment] metadata "
            "used by `tw activate` to activate a Conda environment. Only "
            "type=conda is supported."
        ),
    )
    env_subparsers = parser_project_env.add_subparsers(
        dest="env_command",
        required=True,
    )

    parser_project_env_show = env_subparsers.add_parser(
        "show",
        help="Show the configured project activation environment.",
        description=(
            "Resolve a Taurworks project and show configured "
            "[activation.environment] metadata when present."
        ),
    )
    parser_project_env_show.add_argument(
        "path_or_name",
        nargs="?",
        help=(
            "Optional project path or name. Defaults to the current project "
            "when run inside Taurworks metadata."
        ),
    )
    parser_project_env_show.set_defaults(project_parser=parser_project)

    parser_project_env_set = env_subparsers.add_parser(
        "set",
        help="Set the configured project Conda activation environment.",
        description=(
            "Set [activation.environment] type=conda and name=ENV_NAME for a "
            "resolved project. Existing metadata is overwritten explicitly by "
            "this command; use --project to target a project other than the "
            "current one."
        ),
    )
    parser_project_env_set.add_argument(
        "env_name",
        metavar="ENV_NAME",
        help="Conda environment name to record for activation.",
    )
    parser_project_env_set.add_argument(
        "--project",
        dest="path_or_name",
        help=(
            "Optional project path or name. Defaults to the current project "
            "when run inside Taurworks metadata."
        ),
    )
    parser_project_env_set.set_defaults(project_parser=parser_project)

    parser_project_trust = project_subparsers.add_parser(
        "trust",
        help="Show, grant, or revoke trust for a project's legacy setup script.",
        description=(
            "Manage per-project trust records (script path + sha256 content "
            "digest) used to gate `tw activate` sourcing of a legacy "
            "Admin/project-setup.source script. Trust records are stored only "
            "in the user-owned global config, never inside any project "
            "directory, so project content can never grant itself trust. "
            "Also requires `taurworks config legacy-sourcing enable`."
        ),
    )
    trust_subparsers = parser_project_trust.add_subparsers(
        dest="trust_command",
        required=True,
    )

    parser_project_trust_set = trust_subparsers.add_parser(
        "set",
        help="Trust a project's current legacy setup script content.",
        description=(
            "Record the current sha256 digest of the resolved project's "
            "Admin/project-setup.source as trusted. Always overwrites any "
            "existing trust record for the project; re-run this after "
            "reviewing an edited script to re-trust it."
        ),
    )
    parser_project_trust_set.add_argument(
        "path_or_name",
        nargs="?",
        help=(
            "Optional project path or name. Defaults to the current project "
            "when run inside Taurworks metadata."
        ),
    )
    parser_project_trust_set.set_defaults(project_parser=parser_project)

    parser_project_trust_unset = trust_subparsers.add_parser(
        "unset",
        help="Remove a project's trust record.",
    )
    parser_project_trust_unset.add_argument(
        "path_or_name",
        nargs="?",
        help=(
            "Optional project path or name. Defaults to the current project "
            "when run inside Taurworks metadata."
        ),
    )
    parser_project_trust_unset.set_defaults(project_parser=parser_project)

    parser_project_trust_list = trust_subparsers.add_parser(
        "list",
        help="List all trust records in the global config (read-only).",
    )
    parser_project_trust_list.set_defaults(project_parser=parser_project)
    parser_project_trust.set_defaults(project_parser=parser_project)

    parser_project_create = project_subparsers.add_parser(
        "create",
        help=(
            "Create a new project root, then safely initialize Taurworks "
            "metadata without overwriting files."
        ),
        description=(
            "Create a new project root directory when needed, then delegate "
            "to the same safe, idempotent Taurworks metadata initialization "
            "used by project init for existing/current roots. Bare NAME targets use "
            "the configured "
            "workspace root by default. Use --local for cwd-relative creation "
            "or --path PATH for explicit path creation."
        ),
    )
    parser_project_create.add_argument(
        "path_or_name",
        nargs="?",
        help=(
            "Optional project name or explicit path-like target. Bare NAME "
            "creates under the configured workspace root unless --local or "
            "--path is supplied. Omitting NAME remains a compatibility alias "
            "for current-directory initialization."
        ),
    )
    target_group = parser_project_create.add_mutually_exclusive_group()
    target_group.add_argument(
        "--local",
        action="store_true",
        help="Create bare NAME under the current working directory.",
    )
    target_group.add_argument(
        "--path",
        help=(
            "Explicit project root path to create. When NAME is also supplied, "
            "PATH's basename must match NAME so NAME is not ignored."
        ),
    )
    parser_project_create.add_argument(
        "--working-dir",
        help=(
            "Optional project-root-relative default working directory to record. "
            "Missing directories are recorded without being created unless "
            "--create-working-dir is supplied."
        ),
    )
    parser_project_create.add_argument(
        "--create-working-dir",
        action="store_true",
        help=(
            "Create a missing --working-dir directory after validating that it "
            "stays inside the new project root."
        ),
    )
    parser_project_create.add_argument(
        "--nested",
        action="store_true",
        help=(
            "Allow intentional nested same-name project creation when the current "
            "project or current directory already has NAME."
        ),
    )
    parser_project_create.add_argument(
        "--env",
        help=(
            "Optional Conda environment name to record as "
            "[activation.environment] type=conda for this project."
        ),
    )
    parser_project_create.set_defaults(project_parser=parser_project)

    parser_project_activate = project_subparsers.add_parser(
        "activate",
        help=(
            "Resolve a project and print read-only shell activation guidance "
            "without mutating the shell."
        ),
        description=(
            "Resolve a project and print activation instructions. This command "
            "is read-only and does not source scripts, activate environments, "
            "or change the current shell."
        ),
    )
    parser_project_activate.add_argument(
        "path_or_name",
        nargs="?",
        help=(
            "Optional project path or name. Defaults to the current project "
            "when run inside Taurworks metadata."
        ),
    )
    parser_project_activate.add_argument(
        "--print",
        dest="print_only",
        action="store_true",
        help="Print human-readable activation guidance (read-only).",
    )
    parser_project_activate.add_argument(
        "--shell",
        action="store_true",
        help=(
            "Print machine-readable shell assignments for the sourced tw helper "
            "(read-only in this process)."
        ),
    )
    parser_project_activate.set_defaults(project_parser=parser_project)

    parser_project.set_defaults(project_parser=parser_project)

    # `dev` namespace
    parser_dev = subparsers.add_parser(
        "dev",
        help="Repository/developer workflow commands and diagnostics.",
        description=(
            "Repository/developer workflow namespace. Provides read-only "
            "diagnostics (where, status) and a delegate-only v1 workflow-"
            "automation slice (clean, test, smoke, lint, format, build); "
            "broader automation remains future work."
        ),
    )
    dev_subparsers = parser_dev.add_subparsers(
        dest="dev_command",
        required=False,
    )

    parser_dev_where = dev_subparsers.add_parser(
        "where",
        help="Show repository/workspace diagnostics (read-only).",
        description=(
            "Report current repository/developer workspace context without "
            "changing files, shell state, or environments."
        ),
    )
    parser_dev_where.set_defaults(dev_parser=parser_dev)

    parser_dev_status = dev_subparsers.add_parser(
        "status",
        help="Show a minimal repository/workspace status summary (read-only).",
        description=(
            "Report a small read-only developer workspace summary. Detailed "
            "VCS and workflow automation are future work and no git commands "
            "are run."
        ),
    )
    parser_dev_status.set_defaults(dev_parser=parser_dev)

    for _dev_v1_name, _dev_v1_help in (
        ("clean", "Delegate to a configured or project-local clean command."),
        ("test", "Delegate to a configured or project-local test command."),
        ("smoke", "Delegate to a configured or project-local smoke-test command."),
        ("lint", "Delegate to a configured or project-local lint command."),
        ("format", "Delegate to a configured or project-local format command."),
        ("build", "Delegate to a configured or project-local build command."),
    ):
        _parser_dev_v1 = dev_subparsers.add_parser(
            _dev_v1_name,
            help=_dev_v1_help,
            description=(
                f"{_dev_v1_help} Resolves via an explicit "
                f"[dev.commands].{_dev_v1_name} entry in the project root's "
                f".taurworks/config.toml (Tier 1), then a project-local "
                f"scripts/{_dev_v1_name} file relative to the resolved "
                "working directory (Tier 2). Fails clearly if neither "
                "resolves."
            ),
        )
        _parser_dev_v1.set_defaults(dev_parser=parser_dev)

    parser_dev.set_defaults(dev_parser=parser_dev)

    # Host-side provider lifecycle operations. `tw activate` is the normal
    # entry point; this namespace keeps container invocation out of shell code.
    parser_environment = subparsers.add_parser(
        "environment",
        help="Run development-environment provider operations.",
    )
    environment_subparsers = parser_environment.add_subparsers(
        dest="environment_command",
        required=False,
    )
    parser_environment_enter = environment_subparsers.add_parser(
        "enter",
        help="Enter a project's interactive Dev Container from the host.",
    )
    parser_environment_enter.add_argument(
        "path_or_name",
        nargs="?",
        help="Optional project path or name; defaults to the current project.",
    )
    parser_environment_enter.add_argument(
        "--entry-marker",
        help=argparse.SUPPRESS,
    )
    parser_environment_enter.set_defaults(environment_parser=parser_environment)
    parser_environment_prepare = environment_subparsers.add_parser(
        "prepare",
        help="Validate and start a project's reusable Dev Container.",
    )
    parser_environment_prepare.add_argument(
        "path_or_name",
        nargs="?",
        help="Optional project path or name; defaults to the current project.",
    )
    parser_environment_prepare.set_defaults(environment_parser=parser_environment)
    parser_environment.set_defaults(environment_parser=parser_environment)

    # `shell` namespace
    parser_shell = subparsers.add_parser(
        "shell",
        help="Print sourceable Taurworks shell helper integration.",
        description=(
            "Shell helper commands for explicit, user-sourced shell integration. "
            "These commands do not edit shell startup files."
        ),
    )
    shell_subparsers = parser_shell.add_subparsers(
        dest="shell_command",
        required=False,
    )

    parser_shell_print = shell_subparsers.add_parser(
        "print",
        help="Print the packaged sourceable Taurworks shell helper.",
        description=(
            "Print the packaged Taurworks shell helper to stdout so it can be "
            "reviewed, redirected, or sourced manually."
        ),
    )
    parser_shell_print.set_defaults(shell_parser=parser_shell)
    parser_shell.set_defaults(shell_parser=parser_shell)

    # `legacy` namespace
    parser_legacy = subparsers.add_parser(
        "legacy",
        help="Inspect and migrate legacy Admin/project-setup.source projects.",
        description=(
            "Conservative, read-only inspection and opt-in migration of legacy "
            "Admin/project-setup.source scripts into declarative "
            ".taurworks/config.toml fields. Never executes or sources legacy scripts."
        ),
    )
    legacy_subparsers = parser_legacy.add_subparsers(
        dest="legacy_command",
        required=False,
    )

    parser_legacy_inspect = legacy_subparsers.add_parser(
        "inspect",
        help="Report detected legacy setup patterns (read-only).",
        description=(
            "Read and classify Admin/project-setup.source into common patterns "
            "without executing or sourcing it. Export values are always redacted."
        ),
    )
    parser_legacy_inspect.add_argument(
        "path_or_name", nargs="?", metavar="PROJECT", help="Project name or path."
    )
    parser_legacy_inspect.set_defaults(legacy_parser=parser_legacy)

    parser_legacy_migrate = legacy_subparsers.add_parser(
        "migrate",
        help="Propose or apply declarative config for detected legacy patterns.",
        description=(
            "Propose (default) or apply (--apply) unambiguous declarative "
            ".taurworks/config.toml fields for detected legacy setup patterns. "
            "Existing config values are never overwritten."
        ),
    )
    parser_legacy_migrate.add_argument(
        "path_or_name", nargs="?", metavar="PROJECT", help="Project name or path."
    )
    parser_legacy_migrate.add_argument(
        "--apply",
        action="store_true",
        help="Write the proposed changes to .taurworks/config.toml (default is dry run).",
    )
    parser_legacy_migrate.set_defaults(legacy_parser=parser_legacy)
    parser_legacy.set_defaults(legacy_parser=parser_legacy)

    args = parser.parse_args(argv)

    if args.command == "projects":
        manager.list_projects(show_details=args.details)
    elif args.command == "create":
        manager.create_project(
            args.project_name,
            python_version=args.python,
            packages=args.packages,
            env_file=args.file,
            create_env=args.create_env,
            debug=_debug_enabled(args),
        )
    elif args.command == "refresh":
        manager.refresh_project(
            args.project_name,
            python_version=args.python,
            packages=args.packages,
            env_file=args.file,
            create_env=args.create_env,
            debug=_debug_enabled(args),
        )
    elif args.command == "config":
        _handle_config_command(args)
    elif args.command == "workspace":
        _handle_workspace_command(args)
    elif args.command == "dev":
        _handle_dev_command(args)
    elif args.command == "environment":
        _handle_environment_command(args)
    elif args.command == "activate":
        manager.activate_project(args.project_name)
    elif args.command == "root":
        _emit_project_path(args.path_or_name, "root", "taurworks root")
    elif args.command == "working":
        _emit_project_path(args.path_or_name, "working", "taurworks working")
    elif args.command == "setup":
        diagnostics = setup_command.gather_setup_diagnostics()
        print(setup_command.format_setup_output(diagnostics))
    elif args.command == "shell":
        _handle_shell_command(args)
    elif args.command == "legacy":
        _handle_legacy_command(args)
    elif args.command == "project":
        if (
            args.project_command == "init"
            and args.create_working_dir
            and args.working_dir is None
        ):
            parser_project_init.error("--create-working-dir requires --working-dir")
        if (
            args.project_command == "create"
            and args.create_working_dir
            and args.working_dir is None
        ):
            parser_project_create.error("--create-working-dir requires --working-dir")
        if args.project_command == "activate" and not (args.print_only or args.shell):
            parser_project.error(
                "project activate currently requires --print or --shell and is read-only."
            )
        if args.project_command == "activate" and args.print_only and args.shell:
            parser_project.error(
                "project activate accepts only one of --print or --shell."
            )
        _handle_project_command(args)


if __name__ == "__main__":
    main()
