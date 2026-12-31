import os
import pathlib
import re
import sys
import shlex
import subprocess
import tomllib

from taurworks import global_config
from taurworks import project_internals

TAURWORKS_WORKSPACE = os.getenv(
    "TAURWORKS_WORKSPACE", os.path.expanduser("~/Workspace")
)

PROJECT_STATUS_INITIALIZED = "initialized"
PROJECT_STATUS_WORKSPACE_ONLY = "workspace-only"
PROJECT_STATUS_LEGACY_ADMIN = "legacy-admin"
PROJECT_SOURCE_REGISTERED = "registered"
PROJECT_SOURCE_WORKSPACE = "workspace"
PROJECT_SOURCE_CURRENT = "current"
CONDA_ENV_LIST_TIMEOUT_SECONDS = 2
# Creating an environment is refused when the listing fails, so that check
# waits far longer than the read-only project listing does: a cold
# `conda env list` can take several seconds.
CONDA_ENV_LIST_CREATE_TIMEOUT_SECONDS = 30


DEFAULT_PYTHON_VERSION = "3.11"


class CondaUnavailableError(Exception):
    """Raised when the list of Conda environments could not be fetched.

    "Could not ask Conda" is a different answer from "Conda has no such
    environment"; callers must not treat one as the other.
    """


def configured_workspace_path() -> pathlib.Path | None:
    """Return the configured global workspace root, if it is safely available."""
    try:
        config = global_config.read_config()
        global_config.validate_schema_version(config)
        configured_root = global_config.configured_workspace_root(config)
        if configured_root is None:
            return None
        return global_config.configured_workspace_root_path(configured_root)
    except (
        global_config.GlobalConfigError,
        OSError,
        tomllib.TOMLDecodeError,
        UnicodeDecodeError,
    ):
        return None


def workspace_path():
    """Return the configured workspace path using global config before env fallback."""
    configured = configured_workspace_path()
    if configured is not None:
        return configured
    return pathlib.Path(
        os.getenv("TAURWORKS_WORKSPACE", os.path.expanduser("~/Workspace"))
    ).expanduser()


def get_conda_environments(timeout=CONDA_ENV_LIST_TIMEOUT_SECONDS):
    """Return the set of existing Conda environment names.

    Raises CondaUnavailableError when `conda env list` cannot be run, exits
    non-zero, or times out. An empty set therefore always means Conda
    answered and reported no environments.
    """
    try:
        result = subprocess.run(
            ["conda", "env", "list"],
            capture_output=True,
            text=True,
            check=True,
            timeout=timeout,
        )
        envs = set()
        for line in result.stdout.split("\n"):
            if line and not line.startswith("#") and " " in line:
                env_name = line.split()[0]  # Extract the environment name
                # Conda paths might appear
                envs.add(os.path.basename(env_name))
        return envs
    except subprocess.TimeoutExpired as e:
        raise CondaUnavailableError(
            f"`conda env list` timed out after {timeout} seconds"
        ) from e
    except subprocess.CalledProcessError as e:
        reason = f"`conda env list` exited with status {e.returncode}"
        stderr_lines = (e.stderr or "").strip().splitlines()
        if stderr_lines:
            reason += f": {stderr_lines[-1].strip()}"
        raise CondaUnavailableError(reason) from e
    except Exception as e:
        raise CondaUnavailableError(str(e)) from e


def create_conda_environment(
    env_name, python_version="3.11", packages=None, env_file=None, debug=False
):
    """Creates a Conda environment if it does not exist.

    Raises CondaUnavailableError, before running any Conda command that
    creates an environment, when the existing environments cannot be listed.
    """
    if env_name in get_conda_environments(
        timeout=CONDA_ENV_LIST_CREATE_TIMEOUT_SECONDS
    ):
        if debug:
            print(f"✔ Conda environment {env_name} already exists.")
        return

    if debug:
        print(f"Creating Conda environment: {env_name} ...")
    if env_file:
        if debug:
            print(f"Using environment file: {env_file}")
        subprocess.run(
            ["conda", "env", "create", "--name", env_name, "--file", env_file],
            check=True,
        )
    else:
        conda_cmd = [
            "conda",
            "create",
            "--name",
            env_name,
            f"python={python_version}",
            "-y",
        ]
        if packages:
            package_list = packages.split(",")
            conda_cmd.extend(package_list)
            if debug:
                print(f"Installing additional packages: {package_list}")

        subprocess.run(conda_cmd, check=True)


def _ensure_conda_environment(
    project_name, env_name, python_version, packages, env_file, debug
):
    """Create the project's Conda environment unless it exists; exit on failure.

    Used by the legacy `create` and `refresh` after they have made the
    project's directories, which are left in place when this exits.
    """
    try:
        create_conda_environment(
            env_name, python_version, packages, env_file, debug=debug
        )
    except CondaUnavailableError as e:
        print(
            f"❌ Error: Could not check for Conda environment '{env_name}': "
            f"{str(e).rstrip('.')}. No environment was created. "
            "Check that `conda` works, then run the command again.",
            file=sys.stderr,
        )
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        # No config has been written yet, so the retry must carry the
        # environment options itself or it would build a default environment.
        retry = ["taurworks", "refresh", project_name, "--create-env"]
        if python_version != DEFAULT_PYTHON_VERSION:
            retry.extend(["--python", str(python_version)])
        if packages:
            retry.extend(["--packages", packages])
        if env_file:
            retry.extend(["--file", env_file])
        print(
            f"❌ Error: Could not create Conda environment '{env_name}': "
            f"`{shlex.join(e.cmd)}` exited with status {e.returncode}. "
            "Project setup stopped; the directories already made were left in "
            "place. Fix the Conda error shown above, then run "
            f"`{shlex.join(retry)}`.",
            file=sys.stderr,
        )
        sys.exit(1)


def _require_encodable_project_name(project_name):
    """Exit with an error when a project name cannot be stored in a config.

    A name that is not valid UTF-8 cannot be written to `config.toml`, so it
    is refused before any directory is created for it.
    """
    try:
        project_name.encode("utf-8")
    except UnicodeEncodeError:
        print(
            f"❌ Error: Project name {ascii(project_name)} is not valid UTF-8, "
            "so it cannot be recorded in a project config. Nothing was created.",
            file=sys.stderr,
        )
        sys.exit(1)


def _make_directory(path, created):
    """Create `path` if it is missing, recording it in `created` when made."""
    if os.path.isdir(path):
        return
    os.makedirs(path, exist_ok=True)
    created.append(f"directory: {path}")


def _exit_on_setup_failure(project_name, error, created):
    """Report a file-system refusal during project setup, then exit."""
    project_dir = os.path.join(TAURWORKS_WORKSPACE, project_name)
    message = project_internals.format_setup_failure(project_dir, error, created)
    print(f"❌ Error: {message}", file=sys.stderr)
    sys.exit(1)


def camel_to_snake(name):
    """Convert CamelCase to snake_case."""
    return re.sub(r"(?<!^)([A-Z])", r"_\1", name).lower()


def _write_initial_project_config(project_root, env_name, repo_dir_name):
    """Write missing declarative activation config; never overwrite existing values.

    Existing config values (including malformed ones this function cannot
    safely interpret) are left untouched; only genuinely missing fields are
    filled in. Returns human-readable descriptions of what was written.
    """
    try:
        config = project_internals.read_project_config(project_root)
    except (project_internals.ProjectConfigError, OSError, tomllib.TOMLDecodeError):
        return []  # config unreadable/invalid; leave it untouched
    changes = []

    try:
        has_environment = (
            project_internals.activation_environment_from_config(config) is not None
        )
    except project_internals.ProjectConfigError:
        has_environment = True  # unreadable activation data; leave untouched

    has_working_dir = project_internals.working_dir_from_config(config) is not None

    config, repairs = project_internals.ensure_minimal_project_config(
        project_root, config
    )
    changes.extend(f"config repair: {repair}" for repair in repairs)

    if not has_environment:
        activation_table = config.get("activation")
        if not isinstance(activation_table, dict):
            activation_table = {}
            config["activation"] = activation_table
        activation_table["environment"] = {"type": "conda", "name": env_name}
        changes.append(f"config: activation.environment.name set to {env_name}")

    if not has_working_dir:
        paths_table = config.get("paths")
        if not isinstance(paths_table, dict):
            paths_table = {}
            config["paths"] = paths_table
        paths_table["working_dir"] = repo_dir_name
        changes.append(f"config: paths.working_dir set to {repo_dir_name}")

    if changes:
        project_internals.write_project_config(project_root, config)
    return changes


def refresh_project(
    project_name,
    python_version="3.11",
    packages=None,
    env_file=None,
    create_env=False,
    debug=False,
):
    """Ensures a project is correctly set up."""
    created = []
    try:
        _refresh_project_steps(
            project_name,
            python_version,
            packages,
            env_file,
            create_env,
            debug,
            created,
        )
    except OSError as error:
        _exit_on_setup_failure(project_name, error, created)


def _refresh_project_steps(
    project_name,
    python_version="3.11",
    packages=None,
    env_file=None,
    create_env=False,
    debug=False,
    created=None,
):
    """Run the steps of `refresh_project`, recording new directories in `created`."""
    if created is None:
        created = []
    _require_encodable_project_name(project_name)
    project_dir = os.path.join(TAURWORKS_WORKSPACE, project_name)
    admin_dir = os.path.join(project_dir, ".taurworks")
    repo_name = camel_to_snake(project_name)
    repo_dir = os.path.join(project_dir, repo_name)
    env_name = f"{project_name}"

    # Ensure workspace exists
    _make_directory(TAURWORKS_WORKSPACE, created)

    # Ensure project directory exists
    if not os.path.exists(project_dir):
        if debug:
            print(f"Creating project directory: {project_dir}")
        _make_directory(project_dir, created)

    # Ensure .taurworks directory exists
    if not os.path.exists(admin_dir):
        if debug:
            print(f"Creating .taurworks directory: {admin_dir}")
        _make_directory(admin_dir, created)

    # Ensure Conda environment exists, only when explicitly requested
    if create_env:
        _ensure_conda_environment(
            project_name, env_name, python_version, packages, env_file, debug
        )
    elif debug:
        print(
            "Skipping Conda environment creation " "(pass --create-env to create one)."
        )
        print(
            f"⚠ Note: `tw activate` will still try to activate Conda "
            f"environment '{env_name}'; it will fail until that environment "
            "exists (pass --create-env, or activate a different environment "
            "manually)."
        )

    # Ensure repository directory exists
    if not os.path.exists(repo_dir):
        if debug:
            print(f"Creating repository directory: {repo_dir}")
        _make_directory(repo_dir, created)

    # Ensure declarative activation config exists (never overwrites existing values)
    config_changes = _write_initial_project_config(
        pathlib.Path(project_dir), env_name, repo_name
    )
    config_path = project_internals.project_config_path(pathlib.Path(project_dir))
    if debug:
        if config_changes:
            print(f"Updating Taurworks config: {config_path}")
            for change in config_changes:
                print(f"  {change}")
        else:
            print(f"✔ Taurworks config already up to date: {config_path}")

    if create_env:
        print(f"✔ Project {project_name} is fully set up.")
    else:
        print(
            f"✔ Project {project_name} metadata is set up, but no Conda "
            f"environment was created (pass --create-env to create '{env_name}')."
        )
    print(f"To activate, run: tw activate {project_name}")


def get_directory_info(path):
    """Returns the total size and number of files in a directory."""
    total_size = 0
    file_count = 0
    dirs = [path]
    while dirs:
        current_dir = dirs.pop()
        try:
            with os.scandir(current_dir) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        dirs.append(entry.path)
                    else:
                        try:
                            if entry.is_file(follow_symlinks=True):
                                file_count += 1
                                total_size += entry.stat(follow_symlinks=True).st_size
                        except OSError:
                            pass
        except OSError:
            pass
    return total_size, file_count


def classify_project_entry(project_dir):
    """Classify a workspace directory for listing and activation guidance."""
    project_path = pathlib.Path(project_dir)
    config_path = project_internals.project_config_path(project_path)
    legacy_setup_path = project_path / "Admin" / "project-setup.source"
    metadata_dir_exists = (project_path / ".taurworks").is_dir()
    status = PROJECT_STATUS_WORKSPACE_ONLY
    if config_path.is_file():
        status = PROJECT_STATUS_INITIALIZED
    elif legacy_setup_path.is_file():
        status = PROJECT_STATUS_LEGACY_ADMIN

    working_dir = "none"
    resolved_working_dir = "none"
    working_dir_configured = False
    working_dir_exists = False
    activation_eligible = False
    if metadata_dir_exists:
        status_message = (
            "workspace metadata directory exists but config.toml is missing; "
            "not initialized for `tw activate`"
        )
    else:
        status_message = "not initialized for `tw activate`"

    if status == PROJECT_STATUS_INITIALIZED:
        status_message = "initialized but no working_dir is configured"
        try:
            config = project_internals.read_project_config(project_path)
            configured_working_dir = project_internals.working_dir_from_config(config)
            if configured_working_dir is not None:
                (
                    relative_working_dir,
                    absolute_working_dir,
                    working_dir_exists,
                ) = project_internals.resolve_configured_working_dir(
                    project_path, configured_working_dir
                )
                working_dir = relative_working_dir.as_posix()
                resolved_working_dir = str(absolute_working_dir)
                working_dir_configured = True
                activation_eligible = working_dir_exists
                if working_dir_exists:
                    status_message = "eligible for `tw activate`"
                else:
                    status_message = (
                        "working_dir is configured but missing on disk; "
                        "not eligible for `tw activate`"
                    )
        except (
            project_internals.ProjectConfigError,
            OSError,
            tomllib.TOMLDecodeError,
            UnicodeDecodeError,
        ) as error:
            status_message = f"initialized but activation metadata is invalid: {error}"
    elif status == PROJECT_STATUS_LEGACY_ADMIN:
        status_message = (
            "legacy Admin/project-setup.source recognized; not sourced by `tw activate`"
        )

    return {
        "name": project_path.name,
        "path": str(project_path),
        "status": status,
        "config_path": str(config_path),
        "metadata_dir_exists": metadata_dir_exists,
        "config_exists": config_path.is_file(),
        "legacy_setup_path": str(legacy_setup_path),
        "legacy_setup_exists": legacy_setup_path.is_file(),
        "working_dir_configured": working_dir_configured,
        "working_dir": working_dir,
        "resolved_working_dir": resolved_working_dir,
        "working_dir_exists": working_dir_exists,
        "activation_eligible": activation_eligible,
        "status_message": status_message,
    }


def discover_workspace_projects(workspace):
    """Return classified direct child directories from an existing workspace."""
    return [
        classify_project_entry(child)
        for child in sorted(workspace.iterdir(), key=lambda path: path.name)
        if child.is_dir()
    ]


def _registered_projects_from_config() -> list[dict[str, object]]:
    """Return registry entries from global config without mutating files."""
    try:
        config = global_config.read_config()
        global_config.validate_schema_version(config)
        projects_table = config.get("projects") or {}
        if not isinstance(projects_table, dict):
            return []
    except (
        global_config.GlobalConfigError,
        OSError,
        tomllib.TOMLDecodeError,
        UnicodeDecodeError,
    ):
        return []

    projects: list[dict[str, object]] = []
    for name in sorted(projects_table):
        entry = projects_table[name]
        if not isinstance(entry, dict):
            continue
        root = entry.get("root")
        if not isinstance(root, str) or not root.strip():
            continue
        project_root = pathlib.Path(root).expanduser()
        if not project_root.is_absolute():
            continue
        projects.append(
            {
                "name": name,
                "path": project_root.resolve(),
            }
        )
    return projects


def _project_row_key(project: dict[str, object]) -> str:
    return str(pathlib.Path(str(project["path"])).resolve())


def mark_project_registered(
    project: dict[str, object],
    registered_name: str,
) -> dict[str, object]:
    """Return a project classification row annotated as globally registered."""
    marked = dict(project)
    marked["registered"] = True
    marked["registered_name"] = registered_name
    marked["source"] = (
        f"{project.get('source', PROJECT_SOURCE_WORKSPACE)}+{PROJECT_SOURCE_REGISTERED}"
    )
    return marked


def gather_global_projects() -> list[dict[str, object]]:
    """Return workspace and registry projects with duplicate roots collapsed."""
    projects_by_root: dict[str, dict[str, object]] = {}

    workspace = workspace_path()
    if workspace.is_dir():
        for project in discover_workspace_projects(workspace):
            row = dict(project)
            row["source"] = PROJECT_SOURCE_WORKSPACE
            row["registered"] = False
            row["registered_name"] = "none"
            projects_by_root[_project_row_key(row)] = row

    for registered in _registered_projects_from_config():
        registered_name = str(registered["name"])
        project_root = pathlib.Path(str(registered["path"]))
        project = classify_project_entry(project_root)
        key = _project_row_key(project)
        if key in projects_by_root:
            projects_by_root[key] = mark_project_registered(
                projects_by_root[key],
                registered_name,
            )
        else:
            row = dict(project)
            row["name"] = registered_name
            row["source"] = PROJECT_SOURCE_REGISTERED
            row["registered"] = True
            row["registered_name"] = registered_name
            projects_by_root[key] = row

    return sorted(
        projects_by_root.values(),
        key=lambda project: (str(project["name"]).lower(), str(project["path"])),
    )


def find_registered_project(name: str) -> dict[str, object] | None:
    """Return a globally registered project by registry name."""
    for registered in _registered_projects_from_config():
        if registered["name"] == name:
            project = classify_project_entry(pathlib.Path(str(registered["path"])))
            row = dict(project)
            row["name"] = name
            row["source"] = PROJECT_SOURCE_REGISTERED
            row["registered"] = True
            row["registered_name"] = name
            return row
    return None


def find_workspace_project(name: str) -> dict[str, object] | None:
    """Return a direct child of the configured workspace by display name."""
    workspace = workspace_path()
    candidate = workspace / name
    if not candidate.is_dir():
        return None
    project = classify_project_entry(candidate)
    row = dict(project)
    row["source"] = PROJECT_SOURCE_WORKSPACE
    row["registered"] = False
    row["registered_name"] = "none"
    return row


def find_project_root_for_path(
    start: pathlib.Path,
) -> project_internals.PathDiscovery:
    """Find the project that contains `start` (see config_model.md).

    1. Physical walk: the nearest `.taurworks/` in `start` or its physical
       parents, exactly as before. It always wins when it finds a project.
    2. Working-dir reverse lookup, only when step 1 finds nothing: among the
       already-known projects (registered projects plus immediate workspace
       children, as `taurworks project list` shows), select the one whose
       resolved `paths.working_dir` equals or contains `start`. The deepest
       resolved working_dir wins; an exact tie is returned as ambiguous with
       its candidates, never guessed. Projects with an unconfigured, missing,
       or invalid working_dir are skipped. Nothing is scanned recursively.
    """
    resolved_start = start.resolve()
    physical = project_internals.physical_discovery(resolved_start)
    if physical.root is not None:
        return physical

    try:
        known_projects = gather_global_projects()
    except OSError:
        # The lookup is a best-effort fallback: an unreadable workspace must
        # not break discovery that would otherwise have reported "none".
        return physical
    best_depth = -1
    matches: list[dict[str, object]] = []
    for project in known_projects:
        if not project.get("working_dir_exists"):
            continue
        target_text = str(project.get("resolved_working_dir", "none"))
        if target_text == "none":
            continue
        target = pathlib.Path(target_text)
        if resolved_start != target and target not in resolved_start.parents:
            continue
        depth = len(target.parts)
        if depth > best_depth:
            best_depth = depth
            matches = [project]
        elif depth == best_depth:
            matches.append(project)

    if not matches:
        return physical
    if len(matches) > 1:
        return project_internals.PathDiscovery(
            root=None,
            source=project_internals.DiscoverySource.WORKING_DIR_REVERSE_LOOKUP_AMBIGUOUS,
            candidates=tuple(pathlib.Path(str(match["path"])) for match in matches),
        )
    match = matches[0]
    return project_internals.PathDiscovery(
        root=pathlib.Path(str(match["path"])),
        source=project_internals.DiscoverySource.WORKING_DIR_REVERSE_LOOKUP,
        matched_project=str(match["name"]),
    )


def find_current_project(
    cwd: pathlib.Path | None = None,
) -> tuple[dict[str, object] | None, project_internals.PathDiscovery]:
    """Return the project containing the cwd, with how it was discovered.

    The row is None when nothing was found or the lookup was ambiguous; the
    `PathDiscovery` carries the source and any ambiguity candidates.
    """
    search_cwd = cwd if cwd is not None else pathlib.Path.cwd()
    discovery = find_project_root_for_path(search_cwd)
    if discovery.root is None:
        return None, discovery
    project = classify_project_entry(discovery.root)
    row = dict(project)
    row["source"] = PROJECT_SOURCE_CURRENT
    row["registered"] = False
    row["registered_name"] = "none"
    return row, discovery


def configured_conda_environment(project_dir) -> tuple[str | None, str | None]:
    """Return the Conda environment a project is configured to activate.

    The result is `(name, error)`: `name` is the environment named in the
    project's `[activation.environment]` table, or None when the project has
    no config or configures no environment; `error` describes a config that
    could not be read or holds an invalid environment table, and is None
    otherwise. This only reads the project config; it never runs `conda`.
    """
    project_path = pathlib.Path(project_dir)
    if not project_internals.project_config_path(project_path).is_file():
        return None, None
    try:
        config = project_internals.read_project_config(project_path)
        environment = project_internals.activation_environment_from_config(config)
    except (
        project_internals.ProjectConfigError,
        OSError,
        tomllib.TOMLDecodeError,
        UnicodeDecodeError,
    ) as error:
        return None, str(error)
    if environment is None:
        return None, None
    return environment["name"], None


def describe_conda_environment(
    name: str | None, error: str | None, conda_envs: set[str] | None
) -> str:
    """Describe a project's configured Conda environment for the detail listing.

    `conda_envs` is None when the Conda environments could not be listed.
    """
    if error is not None:
        return f"invalid config ({error})"
    if name is None:
        return "none configured"
    if conda_envs is None:
        return f"{name} (unknown: conda unavailable)"
    return f"{name} ({'exists' if name in conda_envs else 'missing'})"


def list_projects(show_details=False):
    """List workspace and registered projects with status classification."""
    projects = gather_global_projects()
    if not projects:
        print("No projects found.")
        return

    configured_environments: dict[int, tuple[str | None, str | None]] = {}
    conda_envs: set[str] | None = set()
    if show_details:
        for index, project in enumerate(projects):
            configured_environments[index] = configured_conda_environment(
                str(project["path"])
            )
        # `conda env list` is only worth running when some listed project
        # actually names an environment to look up.
        if any(name is not None for name, _ in configured_environments.values()):
            try:
                conda_envs = get_conda_environments()
            except CondaUnavailableError as e:
                print(f"Warning: Could not fetch Conda environments: {e}")
                conda_envs = None
    name_width = max(len(str(project["name"])) for project in projects)
    status_width = max(len(str(project["status"])) for project in projects)

    print("Available projects:\n")
    for index, project in enumerate(projects):
        if show_details:
            project_dir = str(project["path"])
            environment_name, environment_error = configured_environments[index]
            conda_env_description = describe_conda_environment(
                environment_name, environment_error, conda_envs
            )
            dir_size, file_count = get_directory_info(project_dir)
            size_str = f"{dir_size / (1024*1024):.2f} MB"
            print(f"- {project['name']}")
            print(f"  ├── Status: {project['status']}")
            print(f"  ├── Source: {project['source']}")
            print(f"  ├── Registered: {'✔' if project['registered'] else '✘'}")
            print(f"  ├── Registered Name: {project['registered_name']}")
            print(f"  ├── Path: {project['path']}")
            print(f"  ├── Metadata Dir Exists: {project['metadata_dir_exists']}")
            print(f"  ├── Config: {project['config_path']}")
            print(f"  ├── Config Exists: {'✔' if project['config_exists'] else '✘'}")
            print(
                "  ├── Legacy Admin Setup: "
                f"{'✔' if project['legacy_setup_exists'] else '✘'} "
                f"({project['legacy_setup_path']})"
            )
            print(
                "  ├── Activation Eligible: "
                f"{'✔' if project['activation_eligible'] else '✘'}"
            )
            print(f"  ├── Working Dir: {project['working_dir']}")
            print(f"  ├── Resolved Working Dir: {project['resolved_working_dir']}")
            print(f"  ├── Working Dir Exists: {project['working_dir_exists']}")
            print(f"  ├── Status Message: {project['status_message']}")
            print(f"  ├── Conda Env: {conda_env_description}")
            print(f"  ├── Files: {file_count}, Size: {size_str}\n")
        else:
            print(
                f"- {str(project['name']).ljust(name_width)}    "
                f"{str(project['status']).ljust(status_width)}    "
                f"{project['source']}"
            )


def create_project(
    project_name,
    python_version="3.11",
    packages=None,
    env_file=None,
    create_env=False,
    debug=False,
):
    """Creates a new project with the predefined structure."""
    created = []
    try:
        _create_project_steps(
            project_name,
            python_version,
            packages,
            env_file,
            create_env,
            debug,
            created,
        )
    except OSError as error:
        _exit_on_setup_failure(project_name, error, created)


def _create_project_steps(
    project_name,
    python_version="3.11",
    packages=None,
    env_file=None,
    create_env=False,
    debug=False,
    created=None,
):
    """Run the steps of `create_project`, recording new directories in `created`."""
    if created is None:
        created = []
    _require_encodable_project_name(project_name)
    project_dir = os.path.join(TAURWORKS_WORKSPACE, project_name)

    # Check if the project already exists
    if os.path.exists(project_dir):
        print(
            f"❌ Error: Project '{project_name}' already exists at {project_dir}.",
            file=sys.stderr,
        )
        sys.exit(1)

    admin_dir = os.path.join(project_dir, ".taurworks")
    repo_dir = os.path.join(project_dir, project_name)
    env_name = f"{project_name}"

    # Ensure workspace exists
    _make_directory(TAURWORKS_WORKSPACE, created)
    _make_directory(project_dir, created)
    _make_directory(admin_dir, created)

    # Create Conda environment, only when explicitly requested
    if create_env:
        _ensure_conda_environment(
            project_name, env_name, python_version, packages, env_file, debug
        )
    elif debug:
        print(
            "Skipping Conda environment creation " "(pass --create-env to create one)."
        )
        print(
            f"⚠ Note: `tw activate` will still try to activate Conda "
            f"environment '{env_name}'; it will fail until that environment "
            "exists (pass --create-env, or activate a different environment "
            "manually)."
        )

    # Create the repository directory
    _make_directory(repo_dir, created)

    # Ensure declarative activation config exists (never overwrites existing values)
    config_changes = _write_initial_project_config(
        pathlib.Path(project_dir), env_name, project_name
    )
    config_path = project_internals.project_config_path(pathlib.Path(project_dir))
    if debug and config_changes:
        print(f"Updating Taurworks config: {config_path}")
        for change in config_changes:
            print(f"  {change}")

    if create_env:
        print(f"✔ Project '{project_name}' created successfully.")
    else:
        print(
            f"✔ Project '{project_name}' metadata created, but no Conda "
            f"environment was created (pass --create-env to create '{env_name}')."
        )
    print(f"To activate, run: tw activate {project_name}")


def activate_project(project_name):
    """Print compatibility activation guidance for a workspace project."""
    project_dir = workspace_path() / project_name
    project = classify_project_entry(project_dir)

    if project["status"] == PROJECT_STATUS_INITIALIZED:
        if project["activation_eligible"]:
            print("Run the following command to activate with the shell helper:\n")
            print(f"tw activate {project_name}")
            return
        print(
            f"Project {project_name} is initialized but is not eligible for `tw activate`."
        )
        print("Run `taurworks project working-dir set [DIR]` to configure it.")
        sys.exit(1)

    if project["status"] == PROJECT_STATUS_LEGACY_ADMIN:
        print(
            f"Project {project_name} is listed as legacy-admin but is not initialized for `tw activate`."
        )
        print("Run `taurworks project init ...` or migrate the legacy setup.")
        sys.exit(1)

    print(
        f"Project {project_name} is listed as workspace-only but is not initialized for `tw activate`."
    )
    print("Run `taurworks project init ...` to initialize it.")
    sys.exit(1)
