import errno
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

from helpers import assert_same_path, parse_cli_fields

from taurworks import cli
from taurworks import project_internals
from taurworks import project_resolution


def _subprocess_env(overrides: dict[str, str] | None = None) -> dict[str, str]:
    repo_root = pathlib.Path(__file__).resolve().parents[1]
    src_path = repo_root / "src"
    isolated_root = (
        pathlib.Path(tempfile.gettempdir()) / f"taurworks-test-env-{os.getpid()}"
    )
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{src_path}{os.pathsep}{existing}" if existing else str(src_path)
    )
    env["HOME"] = str(isolated_root / "home")
    env["XDG_CONFIG_HOME"] = str(isolated_root / "xdg")
    env.pop("TAURWORKS_WORKSPACE", None)
    env.pop("TAURWORKS_SHELL_HELPER_PATH", None)
    if overrides is not None:
        env.update(overrides)
    return env


def _run_cli(
    args: list[str],
    cwd: pathlib.Path,
    env_overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "taurworks.cli", *args]
    return subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
        env=_subprocess_env(env_overrides),
    )


def _failure_message(args: list[str], result: subprocess.CompletedProcess[str]) -> str:
    cmd = [sys.executable, "-m", "taurworks.cli", *args]
    return (
        f"Command failed: {cmd}\n"
        f"return code: {result.returncode}\n"
        f"stdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}"
    )


def _single_output_path(output: str, key: str) -> pathlib.Path:
    fields = parse_cli_fields(output)
    if key not in fields:
        raise AssertionError(f"Expected {key!r} in output:\n{output}")
    return pathlib.Path(fields[key])


def _activation_command_path(output: str) -> pathlib.Path:
    fields = parse_cli_fields(output)
    command = fields.get("activation_command", "")
    prefix = "cd "
    if not command.startswith(prefix):
        raise AssertionError(
            f"Expected activation_command to start with {prefix!r}: {command!r}"
        )
    return pathlib.Path(command.removeprefix(prefix))


def _project_detail_path(output: str, label: str) -> pathlib.Path:
    prefix = f"├── {label}: "
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if line.startswith(prefix):
            return pathlib.Path(line.removeprefix(prefix))
    raise AssertionError(
        f"Expected project detail label {label!r} in output:\n{output}"
    )


class CliCommandTest(unittest.TestCase):

    def test_top_level_help_alias_matches_help_option(self):
        help_result = _run_cli(["help"], pathlib.Path.cwd())
        option_result = _run_cli(["--help"], pathlib.Path.cwd())
        help_message = _failure_message(["help"], help_result)
        option_message = _failure_message(["--help"], option_result)

        self.assertEqual(help_result.returncode, 0, msg=help_message)
        self.assertEqual(option_result.returncode, 0, msg=option_message)
        self.assertEqual(help_result.stdout, option_result.stdout)
        self.assertIn("usage: taurworks", help_result.stdout, msg=help_message)
        self.assertIn("project", help_result.stdout, msg=help_message)
        self.assertIn("dev", help_result.stdout, msg=help_message)
        self.assertEqual(help_result.stderr, "")

    def test_help_alias_supports_existing_namespace_help(self):
        for namespace in ("config", "workspace", "project", "dev", "shell"):
            with self.subTest(namespace=namespace):
                alias_result = _run_cli(["help", namespace], pathlib.Path.cwd())
                option_result = _run_cli([namespace, "--help"], pathlib.Path.cwd())
                alias_message = _failure_message(["help", namespace], alias_result)
                option_message = _failure_message([namespace, "--help"], option_result)

                self.assertEqual(alias_result.returncode, 0, msg=alias_message)
                self.assertEqual(option_result.returncode, 0, msg=option_message)
                self.assertEqual(alias_result.stdout, option_result.stdout)
                self.assertIn(f"usage: taurworks {namespace}", alias_result.stdout)

    def test_invalid_top_level_command_still_fails(self):
        result = _run_cli(["not-a-command"], pathlib.Path.cwd())
        failure_message = _failure_message(["not-a-command"], result)

        self.assertNotEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("invalid choice", result.stderr, msg=failure_message)

    def test_config_where_reports_xdg_path_read_only(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            config_home = root_path / "xdg"
            result = _run_cli(
                ["config", "where"],
                root_path,
                {"XDG_CONFIG_HOME": str(config_home), "HOME": str(root_path)},
            )
        failure_message = _failure_message(["config", "where"], result)
        self.assertEqual(result.returncode, 0, msg=failure_message)
        fields = parse_cli_fields(result.stdout)
        assert_same_path(
            self,
            fields["config_path"],
            config_home / "taurworks" / "config.toml",
            msg=failure_message,
        )
        self.assertIn("exists: False", result.stdout, msg=failure_message)
        self.assertIn("xdg_source: XDG_CONFIG_HOME", result.stdout, msg=failure_message)
        self.assertIn("read_only: True", result.stdout, msg=failure_message)
        self.assertIn("mutation_performed: False", result.stdout, msg=failure_message)

    def test_workspace_show_without_config_does_not_write(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            result = _run_cli(
                ["workspace", "show"],
                root_path,
                {"HOME": str(root_path), "XDG_CONFIG_HOME": str(root_path / "xdg")},
            )
            config_path = root_path / "xdg" / "taurworks" / "config.toml"
            self.assertFalse(config_path.exists())
        failure_message = _failure_message(["workspace", "show"], result)
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("workspace_root: none", result.stdout, msg=failure_message)
        self.assertIn("workspace_root_source: unconfigured", result.stdout)
        self.assertIn("mutation_performed: False", result.stdout, msg=failure_message)

    def test_workspace_set_and_show_use_configured_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            config_home = root_path / "xdg"
            workspace = root_path / "workspace"
            workspace.mkdir()
            env = {"XDG_CONFIG_HOME": str(config_home), "HOME": str(root_path)}
            set_result = _run_cli(["workspace", "set", str(workspace)], root_path, env)
            show_result = _run_cli(["workspace", "show"], root_path, env)
            config_data = tomllib.loads(
                (config_home / "taurworks" / "config.toml").read_text(encoding="utf-8")
            )

        set_message = _failure_message(["workspace", "set", str(workspace)], set_result)
        show_message = _failure_message(["workspace", "show"], show_result)
        self.assertEqual(set_result.returncode, 0, msg=set_message)
        set_fields = parse_cli_fields(set_result.stdout)
        assert_same_path(self, set_fields["workspace_root"], workspace, msg=set_message)
        self.assertIn("mutation_performed: True", set_result.stdout)
        self.assertEqual(show_result.returncode, 0, msg=show_message)
        show_fields = parse_cli_fields(show_result.stdout)
        self.assertEqual("configured", show_fields["workspace_root_source"])
        assert_same_path(
            self, show_fields["workspace_root"], workspace, msg=show_message
        )
        assert_same_path(self, config_data["workspace"]["root"], workspace)

    def test_dev_namespace_help_lists_read_only_diagnostics(self):
        result = _run_cli(["dev", "--help"], pathlib.Path.cwd())
        failure_message = _failure_message(["dev", "--help"], result)
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("repository/developer workflow", result.stdout.lower())
        self.assertIn("where", result.stdout, msg=failure_message)
        self.assertIn("status", result.stdout, msg=failure_message)
        self.assertIn("read-only", result.stdout, msg=failure_message)

    def test_dev_where_outside_project_is_read_only(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            before_entries = sorted(path.name for path in root_path.iterdir())
            result = _run_cli(["dev", "where"], root_path)
            after_entries = sorted(path.name for path in root_path.iterdir())
        failure_message = _failure_message(["dev", "where"], result)
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertEqual(before_entries, after_entries)
        self.assertIn("Taurworks dev workspace diagnostics", result.stdout)
        self.assertIn("project_root: unresolved", result.stdout)
        self.assertIn("working_dir: none", result.stdout)
        self.assertIn("inside_working_dir: False", result.stdout)
        self.assertIn("mutation_performed: False", result.stdout)

    def test_dev_where_inside_configured_working_dir_is_read_only(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            project_dir = workspace / "TestProject"
            repo_dir = project_dir / "repo"
            create_result = _run_cli(
                [
                    "project",
                    "create",
                    "TestProject",
                    "--local",
                    "--working-dir",
                    "repo",
                    "--create-working-dir",
                ],
                workspace,
            )
            create_message = _failure_message(
                [
                    "project",
                    "create",
                    "TestProject",
                    "--local",
                    "--working-dir",
                    "repo",
                    "--create-working-dir",
                ],
                create_result,
            )
            self.assertEqual(create_result.returncode, 0, msg=create_message)
            before_config = (project_dir / ".taurworks" / "config.toml").read_text(
                encoding="utf-8"
            )
            result = _run_cli(["dev", "where"], repo_dir)
            after_config = (project_dir / ".taurworks" / "config.toml").read_text(
                encoding="utf-8"
            )
        failure_message = _failure_message(["dev", "where"], result)
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertEqual(before_config, after_config)
        fields = parse_cli_fields(result.stdout)
        assert_same_path(self, fields["project_root"], project_dir, msg=failure_message)
        self.assertIn("working_dir_configured: True", result.stdout)
        self.assertIn("working_dir: repo", result.stdout)
        assert_same_path(
            self, fields["resolved_working_dir"], repo_dir, msg=failure_message
        )
        self.assertIn("inside_working_dir: True", result.stdout)
        self.assertIn("mutation_performed: False", result.stdout)

    def test_dev_status_reports_future_vcs_work_without_mutation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            before_entries = sorted(path.name for path in root_path.iterdir())
            result = _run_cli(["dev", "status"], root_path)
            after_entries = sorted(path.name for path in root_path.iterdir())
        failure_message = _failure_message(["dev", "status"], result)
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertEqual(before_entries, after_entries)
        self.assertIn("Taurworks dev status", result.stdout)
        self.assertIn("detailed_vcs_status: not implemented", result.stdout)
        self.assertIn("no git commands were run", result.stdout)
        self.assertIn("mutation_performed: False", result.stdout)

    def test_project_list_ignores_real_home_when_env_is_isolated(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            real_home = root_path / "real-home"
            real_workspace = root_path / "real-workspace"
            real_project = real_workspace / "RealProject"
            isolated_home = root_path / "isolated-home"
            isolated_xdg = root_path / "isolated-xdg"
            real_project_config = real_project / ".taurworks" / "config.toml"
            real_project_config.parent.mkdir(parents=True)
            real_project_config.write_text(
                'schema_version = 1\n\n[project]\nname = "RealProject"\n',
                encoding="utf-8",
            )
            real_config = real_home / ".config" / "taurworks" / "config.toml"
            real_config.parent.mkdir(parents=True)
            real_config.write_text(
                f'schema_version = 1\n\n[workspace]\nroot = "{real_workspace}"\n',
                encoding="utf-8",
            )

            unisolated_env = _subprocess_env({"HOME": str(real_home)})
            unisolated_env.pop("XDG_CONFIG_HOME", None)
            unisolated = subprocess.run(
                [sys.executable, "-m", "taurworks.cli", "project", "list"],
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=unisolated_env,
            )
            isolated = _run_cli(
                ["project", "list"],
                root_path,
                {"HOME": str(isolated_home), "XDG_CONFIG_HOME": str(isolated_xdg)},
            )

        unisolated_message = _failure_message(["project", "list"], unisolated)
        self.assertEqual(unisolated.returncode, 0, msg=unisolated_message)
        self.assertIn("project_count: 1", unisolated.stdout, msg=unisolated_message)
        self.assertIn("RealProject", unisolated.stdout, msg=unisolated_message)
        isolated_message = _failure_message(["project", "list"], isolated)
        self.assertEqual(isolated.returncode, 0, msg=isolated_message)
        self.assertIn("project_count: 0", isolated.stdout, msg=isolated_message)
        self.assertNotIn("RealProject", isolated.stdout, msg=isolated_message)

    def test_project_list_ignores_caller_taurworks_workspace_by_default(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            caller_workspace = root_path / "caller-workspace"
            caller_project_config = (
                caller_workspace / "CallerProject" / ".taurworks" / "config.toml"
            )
            caller_project_config.parent.mkdir(parents=True)
            caller_project_config.write_text(
                'schema_version = 1\n\n[project]\nname = "CallerProject"\n',
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ, {"TAURWORKS_WORKSPACE": str(caller_workspace)}
            ):
                result = _run_cli(["project", "list"], root_path)

        failure_message = _failure_message(["project", "list"], result)
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("project_count: 0", result.stdout, msg=failure_message)
        self.assertNotIn("CallerProject", result.stdout, msg=failure_message)

    def test_project_namespace_help_lists_read_only_commands(self):
        cmd = [sys.executable, "-m", "taurworks.cli", "project", "--help"]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            env=_subprocess_env(),
        )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("where", result.stdout, msg=failure_message)
        self.assertIn("list", result.stdout, msg=failure_message)
        self.assertIn("working-dir", result.stdout, msg=failure_message)
        self.assertIn("read-only", result.stdout, msg=failure_message)

    def test_project_where_help_mentions_read_only_behavior(self):
        cmd = [sys.executable, "-m", "taurworks.cli", "project", "where", "--help"]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            env=_subprocess_env(),
        )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("read-only", result.stdout, msg=failure_message)

    def test_project_init_and_create_help_distinguish_existing_and_new_roots(self):
        init_args = ["project", "init", "--help"]
        create_args = ["project", "create", "--help"]
        init_result = _run_cli(init_args, pathlib.Path.cwd())
        create_result = _run_cli(create_args, pathlib.Path.cwd())
        init_message = _failure_message(init_args, init_result)
        create_message = _failure_message(create_args, create_result)

        self.assertEqual(init_result.returncode, 0, msg=init_message)
        self.assertEqual(create_result.returncode, 0, msg=create_message)
        self.assertIn(
            "existing/current directory", init_result.stdout, msg=init_message
        )
        self.assertIn("use project create", init_result.stdout, msg=init_message)
        self.assertIn("new", init_result.stdout, msg=init_message)
        self.assertIn("roots", init_result.stdout, msg=init_message)
        self.assertIn("new project root", create_result.stdout, msg=create_message)
        self.assertIn("project init for", create_result.stdout, msg=create_message)
        self.assertIn(
            "existing/current roots", create_result.stdout, msg=create_message
        )
        self.assertIn("--create-working-dir", create_result.stdout, msg=create_message)
        self.assertIn("--nested", create_result.stdout, msg=create_message)

    def test_dogfood_create_from_parent_and_target_aware_activation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            project_dir = workspace / "TestProject"
            repo_dir = project_dir / "test_repo"

            create_args = [
                "project",
                "create",
                "TestProject",
                "--local",
                "--working-dir",
                "test_repo",
                "--create-working-dir",
            ]
            create_result = _run_cli(create_args, workspace)
            create_message = _failure_message(create_args, create_result)
            self.assertEqual(create_result.returncode, 0, msg=create_message)
            self.assertTrue(
                (project_dir / ".taurworks" / "config.toml").is_file(),
                msg=create_message,
            )
            self.assertTrue(repo_dir.is_dir(), msg=create_message)
            self.assertIn("working_dir_created: True", create_result.stdout)

            show_args = ["project", "working-dir", "show", "TestProject"]
            show_result = _run_cli(show_args, workspace)
            show_message = _failure_message(show_args, show_result)
            self.assertEqual(show_result.returncode, 0, msg=show_message)
            self.assertEqual(
                project_dir.resolve(),
                _single_output_path(show_result.stdout, "project_root").resolve(),
                msg=show_message,
            )
            self.assertIn("working_dir: test_repo", show_result.stdout)

            activate_args = ["project", "activate", "TestProject", "--print"]
            activate_result = _run_cli(
                activate_args, workspace, {"TAURWORKS_WORKSPACE": str(workspace)}
            )
            activate_message = _failure_message(activate_args, activate_result)
            self.assertEqual(activate_result.returncode, 0, msg=activate_message)
            self.assertEqual(
                project_dir.resolve(),
                _single_output_path(activate_result.stdout, "project_root").resolve(),
                msg=activate_message,
            )
            self.assertEqual(
                repo_dir.resolve(),
                _single_output_path(
                    activate_result.stdout, "resolved_working_dir"
                ).resolve(),
                msg=activate_message,
            )
            self.assertIn("shell_mutation: not performed", activate_result.stdout)

            inside_activate_result = _run_cli(activate_args, project_dir)
            inside_message = _failure_message(activate_args, inside_activate_result)
            self.assertEqual(inside_activate_result.returncode, 0, msg=inside_message)
            self.assertEqual(
                project_dir.resolve(),
                _single_output_path(
                    inside_activate_result.stdout, "project_root"
                ).resolve(),
                msg=inside_message,
            )
            self.assertIn(
                "resolved_by: current_project_name", inside_activate_result.stdout
            )
            self.assertNotIn(
                str(project_dir / "TestProject"), inside_activate_result.stdout
            )

    def test_dogfood_init_existing_directory_and_set_working_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            project_dir = workspace / "TestProject"
            repo_dir = project_dir / "test_repo"
            other_repo = project_dir / "other_repo"
            repo_dir.mkdir(parents=True)

            init_args = ["project", "init", "--working-dir", "test_repo"]
            init_result = _run_cli(init_args, project_dir)
            init_message = _failure_message(init_args, init_result)
            self.assertEqual(init_result.returncode, 0, msg=init_message)
            self.assertTrue((project_dir / ".taurworks" / "config.toml").is_file())
            self.assertIn("working_dir: test_repo", init_result.stdout)
            self.assertIn("working_dir_created: False", init_result.stdout)

            activate_args = ["project", "activate", "--print"]
            activate_result = _run_cli(activate_args, project_dir)
            activate_message = _failure_message(activate_args, activate_result)
            self.assertEqual(activate_result.returncode, 0, msg=activate_message)
            self.assertEqual(
                repo_dir.resolve(),
                _single_output_path(
                    activate_result.stdout, "resolved_working_dir"
                ).resolve(),
                msg=activate_message,
            )

            other_repo.mkdir()
            set_args = ["project", "working-dir", "set", "other_repo"]
            set_result = _run_cli(set_args, project_dir)
            set_message = _failure_message(set_args, set_result)
            self.assertEqual(set_result.returncode, 0, msg=set_message)
            self.assertIn("working_dir: other_repo", set_result.stdout)

            show_args = ["project", "working-dir", "show"]
            show_result = _run_cli(show_args, project_dir)
            show_message = _failure_message(show_args, show_result)
            self.assertEqual(show_result.returncode, 0, msg=show_message)
            self.assertIn("working_dir: other_repo", show_result.stdout)

            changed_activate_result = _run_cli(activate_args, project_dir)
            changed_message = _failure_message(activate_args, changed_activate_result)
            self.assertEqual(changed_activate_result.returncode, 0, msg=changed_message)
            self.assertEqual(
                other_repo.resolve(),
                _single_output_path(
                    changed_activate_result.stdout, "resolved_working_dir"
                ).resolve(),
                msg=changed_message,
            )

    def test_project_create_with_env_flag_writes_activation_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            project_dir = workspace / "EnvProject"

            create_args = [
                "project",
                "create",
                "EnvProject",
                "--local",
                "--env",
                "EnvProjectEnv",
                "--working-dir",
                "repo",
                "--create-working-dir",
            ]
            create_result = _run_cli(create_args, workspace)
            create_message = _failure_message(create_args, create_result)
            self.assertEqual(create_result.returncode, 0, msg=create_message)
            self.assertIn("env_requested: True", create_result.stdout)
            self.assertIn("environment_name: EnvProjectEnv", create_result.stdout)

            with open(project_dir / ".taurworks" / "config.toml", "rb") as config_file:
                config = tomllib.load(config_file)
            self.assertEqual(
                "EnvProjectEnv", config["activation"]["environment"]["name"]
            )
            self.assertEqual("conda", config["activation"]["environment"]["type"])

            show_args = ["project", "env", "show", "EnvProject"]
            show_result = _run_cli(show_args, workspace)
            show_message = _failure_message(show_args, show_result)
            self.assertEqual(show_result.returncode, 0, msg=show_message)
            self.assertIn("environment_name: EnvProjectEnv", show_result.stdout)

    def test_project_init_with_env_flag_writes_activation_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = pathlib.Path(temp_dir) / "InitEnvProject"
            project_dir.mkdir(parents=True)

            init_args = ["project", "init", "--env", "InitEnvProjectEnv"]
            init_result = _run_cli(init_args, project_dir)
            init_message = _failure_message(init_args, init_result)
            self.assertEqual(init_result.returncode, 0, msg=init_message)
            self.assertIn("environment_name: InitEnvProjectEnv", init_result.stdout)

            with open(project_dir / ".taurworks" / "config.toml", "rb") as config_file:
                config = tomllib.load(config_file)
            self.assertEqual(
                "InitEnvProjectEnv", config["activation"]["environment"]["name"]
            )

    def test_project_env_set_rejects_invalid_name_without_writing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = pathlib.Path(temp_dir) / "InvalidEnvProject"
            project_dir.mkdir(parents=True)
            init_result = _run_cli(["project", "init"], project_dir)
            self.assertEqual(
                init_result.returncode,
                0,
                msg=_failure_message(["project", "init"], init_result),
            )

            set_args = ["project", "env", "set", "../unsafe"]
            set_result = _run_cli(set_args, project_dir)
            self.assertNotEqual(set_result.returncode, 0)
            self.assertIn(
                "invalid Conda activation environment name", set_result.stdout
            )

            show_result = _run_cli(["project", "env", "show"], project_dir)
            self.assertIn("environment_configured: False", show_result.stdout)

    def test_project_env_set_then_show_round_trips_via_project_flag(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            project_dir = workspace / "RoundTripProject"
            project_dir.mkdir(parents=True)
            init_result = _run_cli(["project", "init"], project_dir)
            self.assertEqual(
                init_result.returncode,
                0,
                msg=_failure_message(["project", "init"], init_result),
            )

            set_args = [
                "project",
                "env",
                "set",
                "RoundTripEnv",
                "--project",
                "RoundTripProject",
            ]
            set_result = _run_cli(set_args, workspace)
            set_message = _failure_message(set_args, set_result)
            self.assertEqual(set_result.returncode, 0, msg=set_message)
            self.assertIn("previous_environment: none", set_result.stdout)
            self.assertIn("environment_name: RoundTripEnv", set_result.stdout)

            show_result = _run_cli(
                ["project", "env", "show", "RoundTripProject"], workspace
            )
            self.assertIn("environment_name: RoundTripEnv", show_result.stdout)

    def test_project_env_set_preserves_multi_line_activation_message(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = pathlib.Path(temp_dir) / "MultiLineMessageProject"
            metadata_dir = project_dir / ".taurworks"
            metadata_dir.mkdir(parents=True)
            config_path = metadata_dir / "config.toml"
            config_path.write_text(
                "schema_version = 1\n"
                "\n"
                "[project]\n"
                'name = "MultiLineMessageProject"\n'
                "\n"
                "[activation]\n"
                'message = """\n'
                "Welcome back.\n"
                '\tRun "scripts/test" first.\n'
                '"""\n'
                'note = "escaped\\nnewline"\n',
                encoding="utf-8",
            )
            expected_message = 'Welcome back.\n\tRun "scripts/test" first.\n'

            set_args = ["project", "env", "set", "MultiLineEnv"]
            set_result = _run_cli(set_args, project_dir)
            self.assertEqual(
                set_result.returncode,
                0,
                msg=_failure_message(set_args, set_result),
            )

            with config_path.open("rb") as config_file:
                rewritten = tomllib.load(config_file)
            self.assertEqual(rewritten["activation"]["message"], expected_message)
            self.assertEqual(rewritten["activation"]["note"], "escaped\nnewline")

            show_result = _run_cli(["project", "env", "show"], project_dir)
            self.assertEqual(
                show_result.returncode,
                0,
                msg=_failure_message(["project", "env", "show"], show_result),
            )
            self.assertIn("environment_name: MultiLineEnv", show_result.stdout)

    def test_config_legacy_sourcing_show_enable_disable_round_trip(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cwd = pathlib.Path(temp_dir)

            # This switch is a single global boolean (no per-test namespacing
            # is possible, unlike named projects/trust records), and other
            # tests sharing this suite's PID-derived isolated global config
            # may have already flipped it. Seed a known starting state.
            _run_cli(["config", "legacy-sourcing", "disable"], cwd)
            initial = _run_cli(["config", "legacy-sourcing", "show"], cwd)
            self.assertEqual(initial.returncode, 0, msg=_failure_message([], initial))
            self.assertIn("legacy_sourcing_enabled: False", initial.stdout)

            enabled = _run_cli(["config", "legacy-sourcing", "enable"], cwd)
            self.assertEqual(enabled.returncode, 0, msg=_failure_message([], enabled))
            self.assertIn("legacy_sourcing_enabled: True", enabled.stdout)

            shown = _run_cli(["config", "legacy-sourcing", "show"], cwd)
            self.assertIn("legacy_sourcing_enabled: True", shown.stdout)

            disabled = _run_cli(["config", "legacy-sourcing", "disable"], cwd)
            self.assertEqual(disabled.returncode, 0, msg=_failure_message([], disabled))
            self.assertIn("legacy_sourcing_enabled: False", disabled.stdout)

    def test_project_trust_set_list_unset_round_trip(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            project_dir = workspace / "LegacyTrustProject"
            admin_dir = project_dir / "Admin"
            admin_dir.mkdir(parents=True)
            (admin_dir / "project-setup.source").write_text(
                "#!/bin/bash\necho hi\n", encoding="utf-8"
            )
            env_overrides = {"TAURWORKS_WORKSPACE": str(workspace)}

            set_args = ["project", "trust", "set", "LegacyTrustProject"]
            set_result = _run_cli(set_args, workspace, env_overrides)
            set_message = _failure_message(set_args, set_result)
            self.assertEqual(set_result.returncode, 0, msg=set_message)
            self.assertIn("previous_digest: none", set_result.stdout)
            self.assertIn("ok: True", set_result.stdout)

            list_result = _run_cli(
                ["project", "trust", "list"], workspace, env_overrides
            )
            self.assertIn("name: LegacyTrustProject", list_result.stdout)
            self.assertIn("digest_matches: True", list_result.stdout)

            unset_args = ["project", "trust", "unset", "LegacyTrustProject"]
            unset_result = _run_cli(unset_args, workspace, env_overrides)
            self.assertEqual(
                unset_result.returncode,
                0,
                msg=_failure_message(unset_args, unset_result),
            )

            # The trust table is process-shared with other tests in this
            # suite (same PID-derived isolated global config), so check that
            # this test's own record is gone rather than asserting the whole
            # table is empty.
            list_after = _run_cli(
                ["project", "trust", "list"], workspace, env_overrides
            )
            self.assertNotIn("name: LegacyTrustProject", list_after.stdout)

    def test_project_trust_set_fails_without_legacy_script(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            project_dir = workspace / "NoLegacyProject"
            project_dir.mkdir(parents=True)
            env_overrides = {"TAURWORKS_WORKSPACE": str(workspace)}

            set_args = ["project", "trust", "set", "NoLegacyProject"]
            result = _run_cli(set_args, workspace, env_overrides)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("nothing to trust", result.stdout)

    def test_activate_shell_payload_reports_legacy_trust_fields(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            project_dir = workspace / "LegacyShellProject"
            admin_dir = project_dir / "Admin"
            admin_dir.mkdir(parents=True)
            (admin_dir / "project-setup.source").write_text(
                "#!/bin/bash\necho hi\n", encoding="utf-8"
            )
            env_overrides = {"TAURWORKS_WORKSPACE": str(workspace)}

            _run_cli(["config", "legacy-sourcing", "enable"], workspace, env_overrides)
            _run_cli(
                ["project", "trust", "set", "LegacyShellProject"],
                workspace,
                env_overrides,
            )

            shell_args = ["project", "activate", "LegacyShellProject", "--shell"]
            result = _run_cli(shell_args, workspace, env_overrides)
            self.assertEqual(
                result.returncode, 0, msg=_failure_message(shell_args, result)
            )
            self.assertIn(
                "TAURWORKS_ACTIVATION_PROJECT_NAME=LegacyShellProject", result.stdout
            )
            self.assertIn(
                "TAURWORKS_ACTIVATION_LEGACY_SOURCING_ENABLED=True", result.stdout
            )
            self.assertIn("TAURWORKS_ACTIVATION_LEGACY_TRUSTED=True", result.stdout)

    def test_project_list_succeeds_without_discovered_projects(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cmd = [sys.executable, "-m", "taurworks.cli", "project", "list"]
            env = _subprocess_env()
            env["XDG_CONFIG_HOME"] = str(pathlib.Path(temp_dir) / "xdg-config")
            result = subprocess.run(
                cmd,
                cwd=temp_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=env,
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("project_count: 0", result.stdout, msg=failure_message)

    def test_project_create_creates_directory_and_scaffolding(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "created-project"
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                str(target_dir),
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            self.assertTrue((target_dir / ".taurworks").is_dir(), msg=failure_message)
            self.assertTrue(
                (target_dir / ".taurworks" / "config.toml").is_file(),
                msg=failure_message,
            )
            self.assertIn(
                "delegated_command: project refresh", result.stdout, msg=failure_message
            )

    def test_project_create_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "idempotent-project"
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                str(target_dir),
            ]
            first = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            second = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        first_message = f"First command failed: {cmd}\nreturn code: {first.returncode}\nstdout:\n{first.stdout}\nstderr:\n{first.stderr}"
        second_message = f"Second command failed: {cmd}\nreturn code: {second.returncode}\nstdout:\n{second.stdout}\nstderr:\n{second.stderr}"
        self.assertEqual(first.returncode, 0, msg=first_message)
        self.assertEqual(second.returncode, 0, msg=second_message)
        self.assertIn("changed: True", first.stdout, msg=first_message)
        self.assertIn("changed: False", second.stdout, msg=second_message)

    def test_project_create_without_working_dir_does_not_invent_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "no-working-dir-project"
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                str(target_dir),
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            config = tomllib.loads(
                (target_dir / ".taurworks" / "config.toml").read_text(encoding="utf-8")
            )
        self.assertEqual("no-working-dir-project", config["project"]["name"])
        self.assertNotIn("paths", config)
        self.assertIn(
            "working_dir_requested: False", result.stdout, msg=failure_message
        )

    def test_project_create_records_working_dir_without_creating_it(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "created-with-working-dir"
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                str(target_dir),
                "--working-dir",
                "repo",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            config = tomllib.loads(
                (target_dir / ".taurworks" / "config.toml").read_text(encoding="utf-8")
            )
        self.assertEqual("created-with-working-dir", config["project"]["name"])
        self.assertEqual("repo", config["paths"]["working_dir"])
        self.assertFalse((target_dir / "repo").exists(), msg=failure_message)
        self.assertIn("working_dir: repo", result.stdout, msg=failure_message)
        self.assertIn("working_dir_exists: False", result.stdout, msg=failure_message)
        self.assertIn("working_dir_created: False", result.stdout, msg=failure_message)

    def test_project_create_with_create_working_dir_creates_and_records_it(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "created-workdir-project"
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                "created-workdir-project",
                "--local",
                "--working-dir",
                "repo",
                "--create-working-dir",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            config = tomllib.loads(
                (target_dir / ".taurworks" / "config.toml").read_text(encoding="utf-8")
            )
            self.assertEqual("repo", config["paths"]["working_dir"])
            self.assertTrue((target_dir / "repo").is_dir(), msg=failure_message)
            self.assertIn(
                "working_dir_created: True", result.stdout, msg=failure_message
            )

    def test_project_create_bare_name_defaults_to_configured_workspace(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            workspace = root_path / "workspace"
            local = root_path / "local"
            workspace.mkdir()
            local.mkdir()
            env = {"XDG_CONFIG_HOME": str(root_path / "xdg"), "HOME": str(root_path)}
            set_result = _run_cli(["workspace", "set", str(workspace)], root_path, env)
            result = _run_cli(["project", "create", "Alpha"], local, env)
            list_result = _run_cli(["projects"], local, env)
            activate_result = _run_cli(
                ["project", "activate", "Alpha", "--print"], local, env
            )
            failure_message = _failure_message(["project", "create", "Alpha"], result)
            self.assertEqual(set_result.returncode, 0, msg=set_result.stderr)
            self.assertEqual(result.returncode, 0, msg=failure_message)
            self.assertTrue(
                (workspace / "Alpha" / ".taurworks" / "config.toml").is_file()
            )
            self.assertFalse((local / "Alpha").exists())
            result_fields = parse_cli_fields(result.stdout)
            assert_same_path(
                self,
                result_fields["project_root"],
                workspace / "Alpha",
                msg=failure_message,
            )
            self.assertIn("target_selection: configured_workspace", result.stdout)
            assert_same_path(
                self, result_fields["workspace_root"], workspace, msg=failure_message
            )
            self.assertEqual(list_result.returncode, 0, msg=list_result.stderr)
            self.assertIn("- Alpha    initialized    workspace", list_result.stdout)
            self.assertEqual(activate_result.returncode, 0, msg=activate_result.stderr)
            activate_fields = parse_cli_fields(activate_result.stdout)
            assert_same_path(
                self,
                activate_fields["project_root"],
                workspace / "Alpha",
                msg=activate_result.stdout + activate_result.stderr,
            )

    def test_project_create_dot_prefixed_name_is_explicit_local_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            workspace = root_path / "workspace"
            local = root_path / "local"
            workspace.mkdir()
            local.mkdir()
            env = {"XDG_CONFIG_HOME": str(root_path / "xdg"), "HOME": str(root_path)}
            _run_cli(["workspace", "set", str(workspace)], root_path, env)
            result = _run_cli(["project", "create", "./Alpha"], local, env)

            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertTrue((local / "Alpha" / ".taurworks" / "config.toml").is_file())
            self.assertFalse((workspace / "Alpha").exists())
            self.assertIn("target_selection: positional_path", result.stdout)
            self.assertIn("path_argument: ./Alpha", result.stdout)

    def test_project_create_dotdot_is_explicit_path_not_workspace_name(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            workspace = root_path / "workspace"
            local = root_path / "local"
            inner = local / "inner"
            workspace.mkdir()
            inner.mkdir(parents=True)
            env = {"XDG_CONFIG_HOME": str(root_path / "xdg"), "HOME": str(root_path)}
            _run_cli(["workspace", "set", str(workspace)], root_path, env)
            result = _run_cli(["project", "create", ".."], inner, env)

            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertTrue((local / ".taurworks" / "config.toml").is_file())
            self.assertFalse((root_path / ".taurworks").exists())
            result_fields = parse_cli_fields(result.stdout)
            assert_same_path(
                self,
                result_fields["project_root"],
                local,
                msg=result.stdout + result.stderr,
            )
            self.assertIn("target_selection: positional_path", result.stdout)
            self.assertIn("path_argument: ..", result.stdout)

    def test_project_create_workspace_default_creates_working_dir_under_workspace(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            workspace = root_path / "workspace"
            local = root_path / "local"
            workspace.mkdir()
            local.mkdir()
            env = {"XDG_CONFIG_HOME": str(root_path / "xdg"), "HOME": str(root_path)}
            _run_cli(["workspace", "set", str(workspace)], root_path, env)
            result = _run_cli(
                [
                    "project",
                    "create",
                    "Alpha",
                    "--working-dir",
                    "repo",
                    "--create-working-dir",
                ],
                local,
                env,
            )
            failure_message = _failure_message(
                ["project", "create", "Alpha", "--working-dir", "repo"], result
            )
            self.assertEqual(result.returncode, 0, msg=failure_message)
            self.assertTrue((workspace / "Alpha" / "repo").is_dir())
            self.assertFalse((local / "Alpha").exists())
            self.assertIn("working_dir_created: True", result.stdout)

    def test_project_create_local_creates_under_cwd(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            workspace = root_path / "workspace"
            local = root_path / "local"
            workspace.mkdir()
            local.mkdir()
            env = {"XDG_CONFIG_HOME": str(root_path / "xdg"), "HOME": str(root_path)}
            _run_cli(["workspace", "set", str(workspace)], root_path, env)
            result = _run_cli(
                [
                    "project",
                    "create",
                    "LocalAlpha",
                    "--local",
                    "--working-dir",
                    "repo",
                    "--create-working-dir",
                ],
                local,
                env,
            )
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertTrue((local / "LocalAlpha" / "repo").is_dir())
            self.assertFalse((workspace / "LocalAlpha").exists())
            self.assertIn("target_selection: local", result.stdout)
            self.assertIn("local_requested: True", result.stdout)

    def test_project_create_explicit_path_creates_at_path_and_warns_outside_workspace(
        self,
    ):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            workspace = root_path / "workspace"
            custom_parent = root_path / "custom"
            workspace.mkdir()
            custom_parent.mkdir()
            env = {"XDG_CONFIG_HOME": str(root_path / "xdg"), "HOME": str(root_path)}
            _run_cli(["workspace", "set", str(workspace)], root_path, env)
            custom = custom_parent / "CustomAlpha"
            result = _run_cli(
                [
                    "project",
                    "create",
                    "CustomAlpha",
                    "--path",
                    str(custom),
                    "--working-dir",
                    "repo",
                    "--create-working-dir",
                ],
                root_path,
                env,
            )
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertTrue((custom / "repo").is_dir())
            self.assertFalse((workspace / "CustomAlpha").exists())
            self.assertIn("target_selection: explicit_path", result.stdout)
            self.assertIn("outside the configured workspace root", result.stdout)

    def test_project_create_local_and_path_are_mutually_exclusive(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            result = _run_cli(
                [
                    "project",
                    "create",
                    "Alpha",
                    "--local",
                    "--path",
                    str(root_path / "Alpha"),
                ],
                root_path,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not allowed with argument", result.stderr)

    def test_project_create_no_configured_workspace_requires_explicit_target(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            env = {"XDG_CONFIG_HOME": str(root_path / "xdg"), "HOME": str(root_path)}
            result = _run_cli(["project", "create", "Alpha"], root_path, env)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((root_path / "Alpha").exists())
        self.assertIn("no configured workspace root", result.stdout)
        self.assertIn("taurworks workspace set PATH", result.stdout)
        self.assertIn("--local", result.stdout)

    def test_project_create_path_does_not_ignore_name(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            result = _run_cli(
                ["project", "create", "Alpha", "--path", str(root_path / "Beta")],
                root_path,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((root_path / "Beta").exists())
        self.assertIn("does not match NAME", result.stdout)

    def test_project_create_refuses_same_name_nested_from_project(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "TestProject"
            (project_dir / ".taurworks").mkdir(parents=True)
            (project_dir / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "TestProject"\n',
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                "TestProject",
                "--local",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((project_dir / "TestProject").exists())
        self.assertIn("refusing to create a nested same-name project", result.stdout)
        self.assertIn("taurworks project init", result.stdout)
        self.assertIn("--nested", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_project_create_refuses_same_name_nested_with_trailing_separator(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "TestProject"
            project_dir.mkdir()
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                "TestProject/",
                "--local",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((project_dir / "TestProject").exists())
        self.assertIn("refusing to create a nested same-name project", result.stdout)
        self.assertIn("--nested", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_project_create_handles_unreadable_current_config_probe(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "CurrentProject"
            (project_dir / ".taurworks" / "config.toml").mkdir(parents=True)
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                "ChildProject",
                "--local",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            self.assertTrue(
                (project_dir / "ChildProject" / ".taurworks" / "config.toml").is_file(),
                msg=failure_message,
            )
            self.assertNotIn("Traceback", result.stderr)

    def test_project_create_refuses_same_name_nested_from_basename(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "TestProject"
            project_dir.mkdir()
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                "TestProject",
                "--local",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((project_dir / "TestProject").exists())
        self.assertIn("refusing to create a nested same-name project", result.stdout)
        self.assertIn("--nested", result.stdout)

    def test_project_create_nested_allows_same_name_child(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "TestProject"
            project_dir.mkdir()
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                "TestProject",
                "--local",
                "--nested",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            nested_project = project_dir / "TestProject"
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            self.assertTrue((nested_project / ".taurworks" / "config.toml").is_file())
            fields = parse_cli_fields(result.stdout)
            assert_same_path(
                self, fields["project_root"], nested_project, msg=failure_message
            )

    def test_project_create_without_name_is_init_compatibility_alias(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            cmd = [sys.executable, "-m", "taurworks.cli", "project", "create"]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            self.assertTrue((root_path / ".taurworks" / "config.toml").is_file())
            self.assertIn("compatibility_alias: True", result.stdout)
            self.assertIn("prefer `taurworks project init`", result.stdout)

    def test_project_create_with_working_dir_is_idempotent_and_preserves_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "safe-project"
            target_dir.mkdir()
            existing_file = target_dir / "notes.txt"
            existing_file.write_text("keep me", encoding="utf-8")
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                str(target_dir),
                "--working-dir",
                "repo",
            ]
            first = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            second = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            first_message = f"First command failed: {cmd}\nreturn code: {first.returncode}\nstdout:\n{first.stdout}\nstderr:\n{first.stderr}"
            second_message = f"Second command failed: {cmd}\nreturn code: {second.returncode}\nstdout:\n{second.stdout}\nstderr:\n{second.stderr}"
            self.assertEqual(first.returncode, 0, msg=first_message)
            self.assertEqual(second.returncode, 0, msg=second_message)
            file_text = existing_file.read_text(encoding="utf-8")
            config = tomllib.loads(
                (target_dir / ".taurworks" / "config.toml").read_text(encoding="utf-8")
            )
        self.assertEqual("keep me", file_text)
        self.assertEqual("repo", config["paths"]["working_dir"])
        self.assertIn("changed: True", first.stdout, msg=first_message)
        self.assertIn("changed: False", second.stdout, msg=second_message)
        self.assertFalse((target_dir / "repo").exists(), msg=second_message)

    def test_project_create_working_dir_reports_config_change_after_refresh(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "refreshed-project"
            refresh_cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "refresh",
                str(target_dir),
            ]
            refresh = subprocess.run(
                refresh_cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            refresh_message = f"Refresh command failed: {refresh_cmd}\nreturn code: {refresh.returncode}\nstdout:\n{refresh.stdout}\nstderr:\n{refresh.stderr}"
            self.assertEqual(refresh.returncode, 0, msg=refresh_message)

            create_cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                str(target_dir),
                "--working-dir",
                "repo",
            ]
            create = subprocess.run(
                create_cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            create_message = f"Create command failed: {create_cmd}\nreturn code: {create.returncode}\nstdout:\n{create.stdout}\nstderr:\n{create.stderr}"
            self.assertEqual(create.returncode, 0, msg=create_message)
            config = tomllib.loads(
                (target_dir / ".taurworks" / "config.toml").read_text(encoding="utf-8")
            )
        self.assertEqual("repo", config["paths"]["working_dir"])
        self.assertIn("changed: True", create.stdout, msg=create_message)
        self.assertIn(
            "config updated: paths.working_dir set to repo",
            create.stdout,
            msg=create_message,
        )
        self.assertIn("working_dir_changed: True", create.stdout, msg=create_message)
        self.assertNotIn("result: no changes needed", create.stdout, msg=create_message)

    def test_project_create_rejects_escaping_working_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "escape-project"
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                str(target_dir),
                "--working-dir",
                "../outside",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target_dir.exists())
        self.assertIn("may not escape", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_project_init_initializes_current_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            existing_file = root_path / "notes.txt"
            existing_file.write_text("keep me", encoding="utf-8")
            cmd = [sys.executable, "-m", "taurworks.cli", "project", "init"]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            config = tomllib.loads(
                (root_path / ".taurworks" / "config.toml").read_text(encoding="utf-8")
            )
            file_text = existing_file.read_text(encoding="utf-8")
            self.assertEqual(root_path.name, config["project"]["name"])
            self.assertEqual("keep me", file_text)
            fields = parse_cli_fields(result.stdout)
            assert_same_path(
                self, fields["project_root"], root_path, msg=failure_message
            )
            self.assertIn("root_exists: True", result.stdout, msg=failure_message)
            self.assertIn("root_created: False", result.stdout, msg=failure_message)

    def test_project_init_initializes_existing_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "ExistingProject"
            target_dir.mkdir()
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(target_dir),
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            self.assertTrue((target_dir / ".taurworks" / "config.toml").is_file())
            fields = parse_cli_fields(result.stdout)
            assert_same_path(
                self, fields["project_root"], target_dir, msg=failure_message
            )
            self.assertIn(
                "working_dir_requested: False", result.stdout, msg=failure_message
            )

    def test_project_init_rejects_missing_project_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "missing-project"
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(target_dir),
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(target_dir.exists())
            self.assertIn("target must be an existing directory", result.stdout)
            self.assertIn("root_exists: False", result.stdout)
            self.assertNotIn("Traceback", result.stderr)

    def test_project_init_is_idempotent_and_preserves_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "idempotent-init"
            target_dir.mkdir()
            existing_file = target_dir / "notes.txt"
            existing_file.write_text("keep me", encoding="utf-8")
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(target_dir),
            ]
            first = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            second = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            first_message = f"First command failed: {cmd}\nreturn code: {first.returncode}\nstdout:\n{first.stdout}\nstderr:\n{first.stderr}"
            second_message = f"Second command failed: {cmd}\nreturn code: {second.returncode}\nstdout:\n{second.stdout}\nstderr:\n{second.stderr}"
            self.assertEqual(first.returncode, 0, msg=first_message)
            self.assertEqual(second.returncode, 0, msg=second_message)
            file_text = existing_file.read_text(encoding="utf-8")
            self.assertEqual("keep me", file_text)
            self.assertIn("changed: True", first.stdout, msg=first_message)
            self.assertIn("changed: False", second.stdout, msg=second_message)
            self.assertIn(
                "result: no changes needed", second.stdout, msg=second_message
            )

    def test_project_init_records_existing_working_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "with-existing-workdir"
            repo_dir = target_dir / "repo"
            repo_dir.mkdir(parents=True)
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(target_dir),
                "--working-dir",
                "repo",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            config = tomllib.loads(
                (target_dir / ".taurworks" / "config.toml").read_text(encoding="utf-8")
            )
            self.assertEqual("repo", config["paths"]["working_dir"])
            self.assertIn("working_dir: repo", result.stdout, msg=failure_message)
            self.assertIn(
                "working_dir_exists: True", result.stdout, msg=failure_message
            )
            self.assertIn(
                "working_dir_created: False", result.stdout, msg=failure_message
            )

    def test_project_init_missing_working_dir_requires_create_flag(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "missing-workdir"
            target_dir.mkdir()
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(target_dir),
                "--working-dir",
                "repo",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((target_dir / "repo").exists())
            self.assertFalse((target_dir / ".taurworks").exists())
            self.assertIn("unless --create-working-dir is supplied", result.stdout)
            self.assertNotIn("Traceback", result.stderr)

    def test_project_init_create_working_dir_creates_and_records_it(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "create-workdir"
            target_dir.mkdir()
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(target_dir),
                "--working-dir",
                "repo",
                "--create-working-dir",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            config = tomllib.loads(
                (target_dir / ".taurworks" / "config.toml").read_text(encoding="utf-8")
            )
            self.assertTrue((target_dir / "repo").is_dir())
            self.assertEqual("repo", config["paths"]["working_dir"])
            self.assertIn(
                "working_dir_created: True", result.stdout, msg=failure_message
            )
            self.assertIn("changed: True", result.stdout, msg=failure_message)

    def test_project_init_rejects_escaping_and_absolute_working_dirs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "bad-workdir"
            target_dir.mkdir()
            escaping_cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(target_dir),
                "--working-dir",
                "../outside",
                "--create-working-dir",
            ]
            escaping = subprocess.run(
                escaping_cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            absolute_cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(target_dir),
                "--working-dir",
                str(target_dir / "repo"),
                "--create-working-dir",
            ]
            absolute = subprocess.run(
                absolute_cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            self.assertNotEqual(escaping.returncode, 0)
            self.assertNotEqual(absolute.returncode, 0)
            self.assertFalse((target_dir / ".taurworks").exists())
            self.assertFalse((root_path / "outside").exists())
            self.assertIn("may not escape", escaping.stdout)
            self.assertIn("absolute paths are not supported", absolute.stdout)
            self.assertNotIn("Traceback", escaping.stderr)
            self.assertNotIn("Traceback", absolute.stderr)

    def test_project_init_resolves_current_project_name_before_child_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "TestProject"
            nested_same_name_dir = project_dir / "TestProject"
            nested_same_name_dir.mkdir(parents=True)
            (project_dir / ".taurworks").mkdir()
            (project_dir / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "TestProject"\n',
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                "TestProject",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            fields = parse_cli_fields(result.stdout)
            assert_same_path(
                self, fields["project_root"], project_dir, msg=failure_message
            )
            self.assertIn(
                "resolved_by: current_project_name",
                result.stdout,
                msg=failure_message,
            )
            self.assertFalse(
                (nested_same_name_dir / ".taurworks").exists(), msg=failure_message
            )

    def test_project_init_resolves_current_basename_before_child_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "TestProject"
            nested_same_name_dir = project_dir / "TestProject"
            nested_same_name_dir.mkdir(parents=True)
            (project_dir / ".taurworks").mkdir()
            (project_dir / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "ConfiguredName"\n',
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                "TestProject",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            fields = parse_cli_fields(result.stdout)
            assert_same_path(
                self, fields["project_root"], project_dir, msg=failure_message
            )
            self.assertIn(
                "resolved_by: current_directory_basename",
                result.stdout,
                msg=failure_message,
            )
            self.assertFalse(
                (nested_same_name_dir / ".taurworks").exists(), msg=failure_message
            )

    def test_project_init_treats_refresh_warnings_as_nonfatal(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "warning-project"
            project_dir.mkdir()
            linked_metadata_dir = root_path / "linked-metadata"
            linked_metadata_dir.mkdir()
            (project_dir / ".taurworks").symlink_to(
                linked_metadata_dir, target_is_directory=True
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(project_dir),
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            self.assertEqual(result.returncode, 0, msg=failure_message)
            self.assertIn("ok: True", result.stdout, msg=failure_message)
            self.assertIn("warnings:", result.stdout, msg=failure_message)
            self.assertIn("metadata path is a symlink", result.stdout)

    def test_project_init_create_working_dir_requires_working_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                "--create-working-dir",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((root_path / ".taurworks").exists())
        self.assertIn("--create-working-dir requires --working-dir", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_project_init_create_working_dir_rejects_existing_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "file-workdir"
            target_dir.mkdir()
            (target_dir / "repo").write_text("not a directory", encoding="utf-8")
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "init",
                str(target_dir),
                "--working-dir",
                "repo",
                "--create-working-dir",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((target_dir / ".taurworks").exists())
            self.assertIn(
                "working_dir target exists but is not a directory", result.stdout
            )
            self.assertNotIn("FileExistsError", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_project_create_rejects_absolute_working_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "absolute-project"
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "create",
                str(target_dir),
                "--working-dir",
                str(target_dir / "repo"),
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target_dir.exists())
        self.assertIn("absolute paths are not supported", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_project_refresh_warns_when_metadata_path_is_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "project-with-bad-metadata"
            target_dir.mkdir()
            (target_dir / ".taurworks").write_text("file", encoding="utf-8")
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "refresh",
                str(target_dir),
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn(
            "metadata path exists but is not a directory",
            result.stdout,
            msg=failure_message,
        )
        self.assertIn(
            "warnings present; review skipped items", result.stdout, msg=failure_message
        )

    def test_project_working_dir_show_reports_unconfigured_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "project-a"
            (project_dir / ".taurworks").mkdir(parents=True)
            (project_dir / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "project-a"\n',
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "working-dir",
                "show",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn(
            "working_dir_configured: False", result.stdout, msg=failure_message
        )
        self.assertIn(
            "No working_dir is configured", result.stdout, msg=failure_message
        )
        self.assertEqual("", result.stderr, msg=failure_message)

    def test_project_working_dir_show_accepts_project_name_from_parent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "TestProject"
            repo_dir = project_dir / "test_repo"
            repo_dir.mkdir(parents=True)
            (project_dir / ".taurworks").mkdir()
            (project_dir / ".taurworks" / "config.toml").write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "TestProject"\n\n'
                    '[paths]\nworking_dir = "test_repo"\n'
                ),
                encoding="utf-8",
            )
            files_before = sorted(
                str(path.relative_to(root_path)) for path in root_path.rglob("*")
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "working-dir",
                "show",
                "TestProject",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            files_after = sorted(
                str(path.relative_to(root_path)) for path in root_path.rglob("*")
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("input: TestProject", result.stdout, msg=failure_message)
        fields = parse_cli_fields(result.stdout)
        assert_same_path(self, fields["project_root"], project_dir, msg=failure_message)
        self.assertIn(
            "resolved_by: existing_path_project_root",
            result.stdout,
            msg=failure_message,
        )
        self.assertIn("working_dir: test_repo", result.stdout, msg=failure_message)
        self.assertEqual(files_before, files_after, msg=failure_message)

    def test_project_working_dir_show_unknown_name_is_safe(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            files_before = sorted(
                str(path.relative_to(root_path)) for path in root_path.rglob("*")
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "working-dir",
                "show",
                "MissingProject",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            files_after = sorted(
                str(path.relative_to(root_path)) for path in root_path.rglob("*")
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("resolved_by: child_path", result.stdout)
        self.assertIn("No Taurworks project metadata found", result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(files_before, files_after)

    def test_project_working_dir_set_writes_relative_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "project-a"
            repo_dir = project_dir / "repo"
            repo_dir.mkdir(parents=True)
            (project_dir / ".taurworks").mkdir()
            (project_dir / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "project-a"\n',
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "working-dir",
                "set",
                "repo",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            config_text = (project_dir / ".taurworks" / "config.toml").read_text(
                encoding="utf-8"
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("working_dir: repo", result.stdout, msg=failure_message)
        self.assertIn('[paths]\nworking_dir = "repo"', config_text)

    def test_project_working_dir_set_without_argument_uses_current_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "project-a"
            repo_dir = project_dir / "repo"
            repo_dir.mkdir(parents=True)
            (project_dir / ".taurworks").mkdir()
            (project_dir / ".taurworks" / "config.toml").write_text(
                '[project]\nname = ""\n',
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "working-dir",
                "set",
            ]
            result = subprocess.run(
                cmd,
                cwd=repo_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            config_text = (project_dir / ".taurworks" / "config.toml").read_text(
                encoding="utf-8"
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("working_dir: repo", result.stdout, msg=failure_message)
        self.assertIn(
            "project.name set to project-a", result.stdout, msg=failure_message
        )
        self.assertIn("schema_version = 1", config_text)
        self.assertIn('name = "project-a"', config_text)
        self.assertIn('working_dir = "repo"', config_text)

    def test_project_working_dir_set_rejects_absolute_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "project-a"
            repo_dir = project_dir / "repo"
            repo_dir.mkdir(parents=True)
            (project_dir / ".taurworks").mkdir()
            (project_dir / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "project-a"\n',
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "working-dir",
                "set",
                str(repo_dir),
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("absolute paths are not supported", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_project_working_dir_set_rejects_escape_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "project-a"
            project_dir.mkdir()
            outside_dir = root_path / "outside"
            outside_dir.mkdir()
            (project_dir / ".taurworks").mkdir()
            (project_dir / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "project-a"\n',
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "working-dir",
                "set",
                "../outside",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("may not escape", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def _write_symlinked_working_dir_project(
        self, root_path: pathlib.Path, working_dir: str | None
    ) -> tuple[pathlib.Path, pathlib.Path]:
        """Create Workspace/proj with proj/working_dir -> Tempspace/proj/working_dir."""
        project_dir = root_path / "Workspace" / "proj"
        (project_dir / ".taurworks").mkdir(parents=True)
        config_text = 'schema_version = 1\n\n[project]\nname = "proj"\n'
        if working_dir is not None:
            config_text += f'\n[paths]\nworking_dir = "{working_dir}"\n'
        (project_dir / ".taurworks" / "config.toml").write_text(
            config_text, encoding="utf-8"
        )
        external = root_path / "Tempspace" / "proj" / "working_dir"
        external.mkdir(parents=True)
        (project_dir / "working_dir").symlink_to(external, target_is_directory=True)
        return project_dir, external

    def test_project_working_dir_set_accepts_symlink_outside_project_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir).resolve()
            project_dir, external = self._write_symlinked_working_dir_project(
                root_path, None
            )
            set_args = ["project", "working-dir", "set", "working_dir"]
            set_result = _run_cli(set_args, cwd=project_dir)
            set_message = _failure_message(set_args, set_result)
            config_text = (project_dir / ".taurworks" / "config.toml").read_text(
                encoding="utf-8"
            )
            activate_args = ["project", "activate", str(project_dir), "--print"]
            activate = _run_cli(activate_args, cwd=root_path)
            activate_message = _failure_message(activate_args, activate)

        self.assertEqual(set_result.returncode, 0, msg=set_message)
        self.assertNotIn("may not escape", set_result.stdout, msg=set_message)
        self.assertIn('working_dir = "working_dir"', config_text, msg=set_message)
        self.assertEqual(activate.returncode, 0, msg=activate_message)
        fields = parse_cli_fields(activate.stdout)
        assert_same_path(
            self, fields["resolved_working_dir"], external, msg=activate_message
        )
        self.assertIn("working_dir_exists: True", activate.stdout, msg=activate_message)
        assert_same_path(
            self,
            _activation_command_path(activate.stdout),
            external,
            msg=activate_message,
        )

    def test_project_create_rejects_in_root_dotdot_working_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "dotdot-project"
            args = [
                "project",
                "create",
                str(target_dir),
                "--working-dir",
                "repo/../repo",
                "--create-working-dir",
            ]
            result = _run_cli(args, cwd=root_path)
            target_exists = target_dir.exists()
        message = _failure_message(args, result)
        self.assertNotEqual(result.returncode, 0, msg=message)
        self.assertFalse(target_exists, msg=message)
        self.assertIn("plain relative path", result.stdout, msg=message)
        self.assertNotIn("Traceback", result.stderr, msg=message)

    def test_project_activate_print_rejects_dangling_working_dir_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir).resolve()
            project_dir, external = self._write_symlinked_working_dir_project(
                root_path, "working_dir"
            )
            external.rmdir()
            args = ["project", "activate", str(project_dir), "--print"]
            result = _run_cli(args, cwd=root_path)
        message = _failure_message(args, result)
        self.assertNotEqual(result.returncode, 0, msg=message)
        self.assertIn("working_dir is invalid", result.stdout, msg=message)
        self.assertIn("dangling symlink", result.stdout, msg=message)
        # Invalid metadata, not the ordinary missing-directory success path.
        self.assertNotIn("directory does not exist", result.stdout, msg=message)
        self.assertIn("activation_command: none", result.stdout, msg=message)
        self.assertNotIn("Traceback", result.stderr, msg=message)

    def test_dev_where_degrades_gracefully_on_looping_working_dir_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir).resolve()
            project_dir = root_path / "proj"
            (project_dir / ".taurworks").mkdir(parents=True)
            (project_dir / ".taurworks" / "config.toml").write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "proj"\n\n'
                    '[paths]\nworking_dir = "loop"\n'
                ),
                encoding="utf-8",
            )
            (project_dir / "loop").symlink_to(project_dir / "loop")
            args = ["dev", "where"]
            result = _run_cli(args, cwd=project_dir)
        message = _failure_message(args, result)
        self.assertEqual(result.returncode, 0, msg=message)
        self.assertIn("symlink loop", result.stdout, msg=message)
        self.assertNotIn("Traceback", result.stderr, msg=message)

    def test_project_init_create_working_dir_refuses_dangling_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir).resolve()
            project_dir = root_path / "proj"
            project_dir.mkdir()
            missing_target = root_path / "Tempspace" / "proj" / "working_dir"
            (project_dir / "working_dir").symlink_to(
                missing_target, target_is_directory=True
            )
            args = [
                "project",
                "init",
                str(project_dir),
                "--working-dir",
                "working_dir",
                "--create-working-dir",
            ]
            result = _run_cli(args, cwd=root_path)
            target_created = missing_target.exists()
            tempspace_created = (root_path / "Tempspace").exists()
            metadata_created = (project_dir / ".taurworks").exists()
        message = _failure_message(args, result)
        self.assertNotEqual(result.returncode, 0, msg=message)
        self.assertIn("dangling symlink", result.stdout, msg=message)
        self.assertFalse(target_created, msg=message)
        self.assertFalse(tempspace_created, msg=message)
        self.assertFalse(metadata_created, msg=message)
        self.assertNotIn("Traceback", result.stderr, msg=message)

    def test_project_working_dir_set_rejects_symlinked_metadata_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            project_dir = root_path / "project-a"
            project_dir.mkdir()
            repo_dir = project_dir / "repo"
            repo_dir.mkdir()
            linked_metadata_dir = root_path / "linked-metadata"
            linked_metadata_dir.mkdir()
            config_path = linked_metadata_dir / "config.toml"
            original_config = 'schema_version = 1\n\n[project]\nname = "project-a"\n'
            config_path.write_text(original_config, encoding="utf-8")
            (project_dir / ".taurworks").symlink_to(
                linked_metadata_dir, target_is_directory=True
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "working-dir",
                "set",
                "repo",
            ]
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            config_text = config_path.read_text(encoding="utf-8")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("metadata path is a symlink", result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(original_config, config_text)

    def test_project_activate_print_reports_configured_working_dir_guidance(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "project-a"
            repo_dir = target_dir / "repo"
            repo_dir.mkdir(parents=True)
            (target_dir / ".taurworks").mkdir()
            (target_dir / ".taurworks" / "config.toml").write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "project-a"\n\n'
                    '[paths]\nworking_dir = "repo"\n'
                ),
                encoding="utf-8",
            )
            files_before = sorted(
                str(path.relative_to(root_path)) for path in root_path.rglob("*")
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "activate",
                str(target_dir),
                "--print",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            files_after = sorted(
                str(path.relative_to(root_path)) for path in root_path.rglob("*")
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn(
            "activation guidance (read-only)", result.stdout, msg=failure_message
        )
        fields = parse_cli_fields(result.stdout)
        assert_same_path(self, fields["project_root"], target_dir, msg=failure_message)
        self.assertIn(
            "working_dir_configured: True", result.stdout, msg=failure_message
        )
        self.assertIn("working_dir: repo", result.stdout, msg=failure_message)
        assert_same_path(
            self, fields["resolved_working_dir"], repo_dir, msg=failure_message
        )
        self.assertIn("working_dir_exists: True", result.stdout, msg=failure_message)
        assert_same_path(
            self, _activation_command_path(result.stdout), repo_dir, msg=failure_message
        )
        self.assertIn(
            "shell_mutation: not performed", result.stdout, msg=failure_message
        )
        self.assertIn("was not executed", result.stdout, msg=failure_message)
        self.assertEqual(files_before, files_after, msg=failure_message)

    def test_project_activate_project_name_from_inside_resolves_current_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "TestProject"
            repo_dir = target_dir / "test_repo"
            repo_dir.mkdir(parents=True)
            (target_dir / "TestProject").mkdir()
            (target_dir / ".taurworks").mkdir()
            (target_dir / ".taurworks" / "config.toml").write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "TestProject"\n\n'
                    '[paths]\nworking_dir = "test_repo"\n'
                ),
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "activate",
                "TestProject",
                "--print",
            ]
            result = subprocess.run(
                cmd,
                cwd=target_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        fields = parse_cli_fields(result.stdout)
        assert_same_path(self, fields["project_root"], target_dir, msg=failure_message)
        self.assertIn(
            "resolved_by: current_project_name", result.stdout, msg=failure_message
        )
        assert_same_path(
            self, fields["resolved_working_dir"], repo_dir, msg=failure_message
        )
        self.assertNotIn(str(target_dir / "TestProject"), result.stdout)

    def test_project_activate_print_reports_unconfigured_working_dir_guidance(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "project-a"
            (target_dir / ".taurworks").mkdir(parents=True)
            (target_dir / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "project-a"\n',
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "activate",
                str(target_dir),
                "--print",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn(
            "working_dir_configured: False", result.stdout, msg=failure_message
        )
        self.assertIn("working_dir: none", result.stdout, msg=failure_message)
        assert_same_path(
            self,
            _activation_command_path(result.stdout),
            target_dir,
            msg=failure_message,
        )
        self.assertIn(
            "No working_dir is configured",
            result.stdout,
            msg=failure_message,
        )
        self.assertIn(
            "shell_mutation: not performed", result.stdout, msg=failure_message
        )

    def test_project_activate_print_reports_missing_working_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "project-a"
            missing_dir = target_dir / "missing-repo"
            (target_dir / ".taurworks").mkdir(parents=True)
            (target_dir / ".taurworks" / "config.toml").write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "project-a"\n\n'
                    '[paths]\nworking_dir = "missing-repo"\n'
                ),
                encoding="utf-8",
            )
            files_before = sorted(
                str(path.relative_to(root_path)) for path in root_path.rglob("*")
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "activate",
                str(target_dir),
                "--print",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            files_after = sorted(
                str(path.relative_to(root_path)) for path in root_path.rglob("*")
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("working_dir: missing-repo", result.stdout, msg=failure_message)
        fields = parse_cli_fields(result.stdout)
        assert_same_path(
            self, fields["resolved_working_dir"], missing_dir, msg=failure_message
        )
        self.assertIn("working_dir_exists: False", result.stdout, msg=failure_message)
        assert_same_path(
            self,
            _activation_command_path(result.stdout),
            missing_dir,
            msg=failure_message,
        )
        self.assertIn("directory does not exist", result.stdout, msg=failure_message)
        self.assertFalse(missing_dir.exists(), msg=failure_message)
        self.assertEqual(files_before, files_after, msg=failure_message)

    def test_project_activate_print_rejects_escaping_working_dir_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            target_dir = root_path / "project-a"
            (target_dir / ".taurworks").mkdir(parents=True)
            (target_dir / ".taurworks" / "config.toml").write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "project-a"\n\n'
                    '[paths]\nworking_dir = "../outside"\n'
                ),
                encoding="utf-8",
            )
            original_config = (target_dir / ".taurworks" / "config.toml").read_text(
                encoding="utf-8"
            )
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "activate",
                str(target_dir),
                "--print",
            ]
            result = subprocess.run(
                cmd,
                cwd=root_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
            current_config = (target_dir / ".taurworks" / "config.toml").read_text(
                encoding="utf-8"
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("working_dir is invalid", result.stdout)
        self.assertIn("may not escape", result.stdout)
        self.assertIn("shell_mutation: not performed", result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(original_config, current_config)

    def test_project_activate_requires_print_flag(self):
        cmd = [sys.executable, "-m", "taurworks.cli", "project", "activate"]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            env=_subprocess_env(),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires --print", result.stderr)

    def test_project_activate_explicit_path_does_not_collapse_to_parent_project(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            parent_project = root_path / "parent-project"
            (parent_project / ".taurworks").mkdir(parents=True)
            (parent_project / ".taurworks" / "config.toml").write_text(
                '[project]\nname = "parent-project"\n', encoding="utf-8"
            )
            (parent_project / "child-project").mkdir()
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "project",
                "activate",
                "./child-project",
                "--print",
            ]
            result = subprocess.run(
                cmd,
                cwd=parent_project,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_subprocess_env(),
            )
        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        fields = parse_cli_fields(result.stdout)
        project_root = pathlib.Path(fields["project_root"])
        self.assertEqual(
            (parent_project / "child-project").resolve(),
            project_root.resolve(),
            msg=failure_message,
        )
        self.assertEqual("child-project", project_root.name, msg=failure_message)
        assert_same_path(
            self,
            _activation_command_path(result.stdout),
            parent_project / "child-project",
            msg=failure_message,
        )

    def test_projects_lists_workspace_entries_with_status_classification(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            initialized = workspace / "Initialized"
            initialized_repo = initialized / "repo"
            initialized_config = initialized / ".taurworks" / "config.toml"
            workspace_only = workspace / "WorkspaceOnly"
            legacy_admin = workspace / "LegacyAdmin"
            legacy_setup = legacy_admin / "Admin" / "project-setup.source"

            initialized_repo.mkdir(parents=True)
            initialized_config.parent.mkdir(parents=True, exist_ok=True)
            initialized_config.write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "Initialized"\n\n'
                    '[paths]\nworking_dir = "repo"\n'
                ),
                encoding="utf-8",
            )
            workspace_only.mkdir()
            legacy_setup.parent.mkdir(parents=True)
            legacy_setup.write_text("echo should-not-run\n", encoding="utf-8")

            env = _subprocess_env()
            env["TAURWORKS_WORKSPACE"] = str(workspace)
            cmd = [sys.executable, "-m", "taurworks.cli", "projects"]
            result = subprocess.run(
                cmd,
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=env,
            )

        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("- Initialized      initialized", result.stdout)
        self.assertIn("- WorkspaceOnly    workspace-only", result.stdout)
        self.assertIn("- LegacyAdmin      legacy-admin", result.stdout)

    def test_projects_details_include_activation_paths_and_legacy_status(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            initialized = workspace / "Initialized"
            initialized_repo = initialized / "repo"
            initialized_config = initialized / ".taurworks" / "config.toml"
            legacy_admin = workspace / "LegacyAdmin"
            legacy_setup = legacy_admin / "Admin" / "project-setup.source"

            initialized_repo.mkdir(parents=True)
            initialized_config.parent.mkdir(parents=True, exist_ok=True)
            initialized_config.write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "Initialized"\n\n'
                    '[paths]\nworking_dir = "repo"\n'
                ),
                encoding="utf-8",
            )
            legacy_setup.parent.mkdir(parents=True)
            legacy_setup.write_text("echo should-not-run\n", encoding="utf-8")

            env = _subprocess_env()
            env["TAURWORKS_WORKSPACE"] = str(workspace)
            cmd = [sys.executable, "-m", "taurworks.cli", "projects", "--details"]
            result = subprocess.run(
                cmd,
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=env,
            )

        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("Status: initialized", result.stdout)
        assert_same_path(self, _project_detail_path(result.stdout, "Path"), initialized)
        assert_same_path(
            self, _project_detail_path(result.stdout, "Config"), initialized_config
        )
        self.assertIn("Activation Eligible: ✔", result.stdout)
        self.assertIn("Working Dir: repo", result.stdout)
        assert_same_path(
            self,
            _project_detail_path(result.stdout, "Resolved Working Dir"),
            initialized_repo,
        )
        self.assertIn("Status: legacy-admin", result.stdout)
        self.assertIn("not sourced by `tw activate`", result.stdout)
        # Neither project configures an environment, so none is reported and
        # the old name-based "Conda Env Exists" line is gone.
        self.assertEqual(result.stdout.count("Conda Env: none configured"), 2)
        self.assertNotIn("Conda Env Exists", result.stdout)

    def test_projects_details_reports_missing_working_dir_as_not_eligible(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            project_dir = workspace / "MissingWorkdir"
            config_path = project_dir / ".taurworks" / "config.toml"
            config_path.parent.mkdir(parents=True)
            config_path.write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "MissingWorkdir"\n\n'
                    '[paths]\nworking_dir = "missing"\n'
                ),
                encoding="utf-8",
            )

            env = _subprocess_env()
            env["TAURWORKS_WORKSPACE"] = str(workspace)
            cmd = [sys.executable, "-m", "taurworks.cli", "projects", "--details"]
            result = subprocess.run(
                cmd,
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=env,
            )

        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 0, msg=failure_message)
        self.assertIn("Status: initialized", result.stdout)
        self.assertIn("Activation Eligible: ✘", result.stdout)
        self.assertIn("Working Dir: missing", result.stdout)
        self.assertIn("Working Dir Exists: False", result.stdout)
        self.assertIn("missing on disk", result.stdout)

    def test_compat_activate_explains_non_initialized_project_status(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            (workspace / "WorkspaceOnly").mkdir()

            env = _subprocess_env()
            env["TAURWORKS_WORKSPACE"] = str(workspace)
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "activate",
                "WorkspaceOnly",
            ]
            result = subprocess.run(
                cmd,
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=env,
            )

        failure_message = f"Command failed: {cmd}\nreturn code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        self.assertEqual(result.returncode, 1, msg=failure_message)
        self.assertIn("listed as workspace-only", result.stdout)
        self.assertIn("taurworks project init", result.stdout)
        self.assertNotIn("migrate the legacy setup", result.stdout)


class DebugFlagCliTest(unittest.TestCase):
    """WI-TAURWORKS-DEBUG-FLAG-0001: --debug / $TAURWORKS_DEBUG."""

    def _run_create(
        self, workspace: pathlib.Path, project_name: str, args: list[str]
    ) -> subprocess.CompletedProcess[str]:
        env = _subprocess_env()
        env["TAURWORKS_WORKSPACE"] = str(workspace)
        env.pop("TAURWORKS_DEBUG", None)
        cmd = [sys.executable, "-m", "taurworks.cli", *args, "create", project_name]
        return subprocess.run(
            cmd,
            cwd=workspace,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            env=env,
        )

    def test_create_default_suppresses_narration(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            result = self._run_create(workspace, "Alpha", [])

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertNotIn("Skipping Conda environment creation", result.stdout)
        self.assertIn("To activate, run: tw activate Alpha", result.stdout)

    def test_create_debug_flag_shows_narration(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            result = self._run_create(workspace, "Alpha", ["--debug"])

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("Skipping Conda environment creation", result.stdout)
        self.assertIn("To activate, run: tw activate Alpha", result.stdout)

    def test_create_taurworks_debug_env_var_shows_narration(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            env = _subprocess_env()
            env["TAURWORKS_WORKSPACE"] = str(workspace)
            env["TAURWORKS_DEBUG"] = "1"
            cmd = [sys.executable, "-m", "taurworks.cli", "create", "Alpha"]
            result = subprocess.run(
                cmd,
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=env,
            )

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("Skipping Conda environment creation", result.stdout)

    def test_create_taurworks_debug_env_var_falsy_value_stays_off(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            env = _subprocess_env()
            env["TAURWORKS_WORKSPACE"] = str(workspace)
            env["TAURWORKS_DEBUG"] = "0"
            cmd = [sys.executable, "-m", "taurworks.cli", "create", "Alpha"]
            result = subprocess.run(
                cmd,
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=env,
            )

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertNotIn("Skipping Conda environment creation", result.stdout)

    def test_create_taurworks_debug_env_var_whitespace_only_stays_off(self):
        # Regression test: `_env_flag_truthy` used to check `if not value`
        # before stripping, so a whitespace-only value (non-empty as a
        # string) skipped that early-false branch and fell through to being
        # treated as truthy -- contradicting its own "empty is falsy"
        # docstring.
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            env = _subprocess_env()
            env["TAURWORKS_WORKSPACE"] = str(workspace)
            env["TAURWORKS_DEBUG"] = "   "
            cmd = [sys.executable, "-m", "taurworks.cli", "create", "Alpha"]
            result = subprocess.run(
                cmd,
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=env,
            )

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertNotIn("Skipping Conda environment creation", result.stdout)

    def test_create_debug_flag_takes_precedence_over_falsy_env_var(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            env = _subprocess_env()
            env["TAURWORKS_WORKSPACE"] = str(workspace)
            env["TAURWORKS_DEBUG"] = "0"
            cmd = [
                sys.executable,
                "-m",
                "taurworks.cli",
                "--debug",
                "create",
                "Alpha",
            ]
            result = subprocess.run(
                cmd,
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=env,
            )

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("Skipping Conda environment creation", result.stdout)


class DevWorkflowAutomationCliTest(unittest.TestCase):
    """WI-DEV-WORKFLOW-AUTOMATION-0001: `taurworks dev` v1 delegation."""

    def _write_executable_script(self, path: pathlib.Path, body: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        path.chmod(path.stat().st_mode | 0o111)

    def test_dev_test_delegates_to_project_local_script(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = pathlib.Path(temp_dir)
            (project_root / ".taurworks").mkdir()
            self._write_executable_script(
                project_root / "scripts" / "test",
                '#!/bin/sh\necho "delegated-test-output"\nexit 3\n',
            )
            result = _run_cli(["dev", "test"], project_root)

        self.assertEqual(
            result.returncode, 3, msg=_failure_message(["dev", "test"], result)
        )
        self.assertIn("delegated-test-output", result.stdout)

    def test_dev_test_reports_clear_failure_when_neither_tier_resolves(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = pathlib.Path(temp_dir)
            (project_root / ".taurworks").mkdir()
            result = _run_cli(["dev", "test"], project_root)

        self.assertEqual(
            result.returncode, 1, msg=_failure_message(["dev", "test"], result)
        )
        self.assertIn("no delegation target found", result.stderr)
        self.assertIn("[dev.commands].test", result.stderr)

    def test_dev_test_malformed_config_fails_clearly_not_with_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = pathlib.Path(temp_dir)
            admin_dir = project_root / ".taurworks"
            admin_dir.mkdir()
            (admin_dir / "config.toml").write_text(
                'schema_version = 1\n\n[dev]\ncommands = "not-a-table"\n',
                encoding="utf-8",
            )
            self._write_executable_script(
                project_root / "scripts" / "test", "#!/bin/sh\nexit 0\n"
            )
            result = _run_cli(["dev", "test"], project_root)

        self.assertEqual(
            result.returncode, 1, msg=_failure_message(["dev", "test"], result)
        )
        self.assertIn("could not be read", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_dev_test_launch_failure_reports_clean_message_not_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = pathlib.Path(temp_dir)
            admin_dir = project_root / ".taurworks"
            admin_dir.mkdir()
            (admin_dir / "config.toml").write_text(
                "schema_version = 1\n\n[dev.commands]\n"
                'test = "/nonexistent/binary-does-not-exist"\n',
                encoding="utf-8",
            )
            result = _run_cli(["dev", "test"], project_root)

        self.assertEqual(
            result.returncode, 1, msg=_failure_message(["dev", "test"], result)
        )
        self.assertIn("failed to run", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_dev_test_config_command_delegates_with_shlex_split(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = pathlib.Path(temp_dir)
            admin_dir = project_root / ".taurworks"
            admin_dir.mkdir()
            bin_dir = project_root / "bin"
            bin_dir.mkdir()
            self._write_executable_script(
                bin_dir / "fake-pytest",
                '#!/bin/sh\necho "ran: $*"\nexit 0\n',
            )
            (admin_dir / "config.toml").write_text(
                "schema_version = 1\n\n"
                "[dev.commands]\n"
                f'test = "{bin_dir / "fake-pytest"} -x --color=no"\n',
                encoding="utf-8",
            )
            result = _run_cli(["dev", "test"], project_root)

        self.assertEqual(
            result.returncode, 0, msg=_failure_message(["dev", "test"], result)
        )
        self.assertIn("ran: -x --color=no", result.stdout)

    def test_dev_command_runs_with_cwd_set_to_nested_working_dir(self):
        # Regression test: the delegated subprocess must run with cwd set
        # to the resolved work_directory_guess (the nested working_dir
        # here), not wherever the invoking process's own cwd happens to
        # be, and Tier 1 config must still be found at project_root even
        # though work_directory_guess is a different, nested directory.
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = pathlib.Path(temp_dir)
            repo_dir = project_root / "repo"
            repo_dir.mkdir()
            (project_root / ".taurworks").mkdir()
            (project_root / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[paths]\nworking_dir = "repo"\n',
                encoding="utf-8",
            )
            self._write_executable_script(
                repo_dir / "scripts" / "test",
                "#!/bin/sh\npwd\nexit 0\n",
            )
            result = _run_cli(["dev", "test"], project_root)

        self.assertEqual(
            result.returncode, 0, msg=_failure_message(["dev", "test"], result)
        )
        assert_same_path(self, result.stdout.strip(), repo_dir)

    def test_dev_test_config_at_project_root_resolves_despite_nested_working_dir(self):
        # Regression test: Tier 1's [dev.commands] must be read from
        # project_root's config.toml even when work_directory_guess
        # resolves to a different, nested working_dir.
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = pathlib.Path(temp_dir)
            repo_dir = project_root / "repo"
            repo_dir.mkdir()
            admin_dir = project_root / ".taurworks"
            admin_dir.mkdir()
            (admin_dir / "config.toml").write_text(
                'schema_version = 1\n\n[paths]\nworking_dir = "repo"\n\n'
                "[dev.commands]\n"
                'test = "echo configured-command-ran"\n',
                encoding="utf-8",
            )
            result = _run_cli(["dev", "test"], project_root)

        self.assertEqual(
            result.returncode, 0, msg=_failure_message(["dev", "test"], result)
        )
        self.assertIn("configured-command-ran", result.stdout)


class SetupCliTest(unittest.TestCase):

    def test_setup_creates_shell_helper_and_tl_source_at_default_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cwd = pathlib.Path(temp_dir)
            home = cwd / "home"
            home.mkdir()
            result = _run_cli(
                ["setup"],
                cwd=cwd,
                env_overrides={"HOME": str(home), "XDG_CONFIG_HOME": ""},
            )
            shell_helper_path = home / ".config" / "taurworks" / "taurworks-shell.sh"
            tl_source_path = home / ".config" / "taurworks" / "tl.source"
            shell_helper_exists = shell_helper_path.exists()
            tl_source_exists = tl_source_path.exists()

        self.assertEqual(result.returncode, 0, msg=_failure_message(["setup"], result))
        self.assertTrue(shell_helper_exists)
        self.assertTrue(tl_source_exists)
        self.assertIn("- created:", result.stdout)
        self.assertIn("source ", result.stdout)

    def test_setup_uses_xdg_config_home_when_set(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cwd = pathlib.Path(temp_dir)
            xdg = cwd / "xdg"
            xdg.mkdir()
            result = _run_cli(
                ["setup"], cwd=cwd, env_overrides={"XDG_CONFIG_HOME": str(xdg)}
            )
            shell_helper_path = xdg / "taurworks" / "taurworks-shell.sh"
            tl_source_path = xdg / "taurworks" / "tl.source"
            shell_helper_exists = shell_helper_path.exists()
            tl_source_exists = tl_source_path.exists()

        self.assertEqual(result.returncode, 0, msg=_failure_message(["setup"], result))
        self.assertTrue(shell_helper_exists)
        self.assertTrue(tl_source_exists)
        self.assertIn(str(shell_helper_path), result.stdout)

    def test_setup_second_run_reports_unchanged(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cwd = pathlib.Path(temp_dir)
            home = cwd / "home"
            home.mkdir()
            env_overrides = {"HOME": str(home), "XDG_CONFIG_HOME": ""}
            _run_cli(["setup"], cwd=cwd, env_overrides=env_overrides)
            second_result = _run_cli(["setup"], cwd=cwd, env_overrides=env_overrides)

        self.assertEqual(
            second_result.returncode,
            0,
            msg=_failure_message(["setup"], second_result),
        )
        self.assertIn("- changed: False", second_result.stdout)
        self.assertIn("- result: no changes needed", second_result.stdout)


class ProjectRegistryCliTest(unittest.TestCase):

    def test_project_register_list_and_unregister_commands(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            config_home = root_path / "xdg"
            project_root = root_path / "hidden-project"
            project_root.mkdir()
            env = {"XDG_CONFIG_HOME": str(config_home), "HOME": str(root_path)}
            register = _run_cli(
                ["project", "register", "HiddenProject", str(project_root)],
                root_path,
                env,
            )
            list_before = _run_cli(["project", "registry", "list"], root_path, env)
            unregister = _run_cli(
                ["project", "unregister", "HiddenProject"],
                root_path,
                env,
            )
            list_after = _run_cli(["project", "registry", "list"], root_path, env)
            config = tomllib.loads(
                (config_home / "taurworks" / "config.toml").read_text(encoding="utf-8")
            )

        register_message = _failure_message(
            ["project", "register", "HiddenProject", str(project_root)], register
        )
        self.assertEqual(register.returncode, 0, msg=register_message)
        self.assertIn("Taurworks project register", register.stdout)
        self.assertIn("name: HiddenProject", register.stdout)
        register_fields = parse_cli_fields(register.stdout)
        assert_same_path(
            self, register_fields["project_root"], project_root, msg=register_message
        )
        self.assertIn("project_config_exists: False", register.stdout)
        self.assertIn("project-local config not found", register.stdout)

        list_before_message = _failure_message(
            ["project", "registry", "list"], list_before
        )
        self.assertEqual(list_before.returncode, 0, msg=list_before_message)
        self.assertIn("Taurworks project registry", list_before.stdout)
        self.assertIn("project_count: 1", list_before.stdout)
        self.assertIn("name: HiddenProject", list_before.stdout)
        list_before_fields = parse_cli_fields(list_before.stdout)
        assert_same_path(
            self, list_before_fields["root"], project_root, msg=list_before_message
        )
        self.assertIn("path_exists: True", list_before.stdout)
        self.assertIn("project_config_exists: False", list_before.stdout)
        self.assertNotIn("collision_policy", list_before.stdout)
        self.assertIn("mutation_performed: False", list_before.stdout)

        unregister_message = _failure_message(
            ["project", "unregister", "HiddenProject"], unregister
        )
        self.assertEqual(unregister.returncode, 0, msg=unregister_message)
        self.assertIn("Taurworks project unregister", unregister.stdout)
        self.assertIn("project_files_deleted: False", unregister.stdout)
        self.assertNotIn("projects", config)

        list_after_message = _failure_message(
            ["project", "registry", "list"], list_after
        )
        self.assertEqual(list_after.returncode, 0, msg=list_after_message)
        self.assertIn("project_count: 0", list_after.stdout)
        self.assertIn("projects: none", list_after.stdout)

    def test_project_register_duplicate_name_fails_without_force(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            config_home = root_path / "xdg"
            first_project = root_path / "first"
            second_project = root_path / "second"
            first_project.mkdir()
            second_project.mkdir()
            env = {"XDG_CONFIG_HOME": str(config_home), "HOME": str(root_path)}
            first = _run_cli(
                ["project", "register", "HiddenProject", str(first_project)],
                root_path,
                env,
            )
            duplicate = _run_cli(
                ["project", "register", "HiddenProject", str(second_project)],
                root_path,
                env,
            )
            forced = _run_cli(
                [
                    "project",
                    "register",
                    "HiddenProject",
                    str(second_project),
                    "--force",
                ],
                root_path,
                env,
            )

        first_message = _failure_message(
            ["project", "register", "HiddenProject", str(first_project)], first
        )
        self.assertEqual(first.returncode, 0, msg=first_message)
        self.assertNotEqual(duplicate.returncode, 0)
        self.assertIn("already registered", duplicate.stdout)
        self.assertIn("--force", duplicate.stdout)
        duplicate_fields = parse_cli_fields(duplicate.stdout)
        assert_same_path(
            self,
            duplicate_fields["config_path"],
            config_home / "taurworks" / "config.toml",
        )
        forced_message = _failure_message(
            ["project", "register", "HiddenProject", str(second_project), "--force"],
            forced,
        )
        self.assertEqual(forced.returncode, 0, msg=forced_message)
        self.assertIn("overwrote_existing: True", forced.stdout)

    def test_project_register_missing_path_requires_allow_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            config_home = root_path / "xdg"
            missing_project = root_path / "missing"
            env = {"XDG_CONFIG_HOME": str(config_home), "HOME": str(root_path)}
            rejected = _run_cli(
                ["project", "register", "MissingProject", str(missing_project)],
                root_path,
                env,
            )
            allowed = _run_cli(
                [
                    "project",
                    "register",
                    "MissingProject",
                    str(missing_project),
                    "--allow-missing",
                ],
                root_path,
                env,
            )

        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("--allow-missing", rejected.stdout)
        allowed_message = _failure_message(
            [
                "project",
                "register",
                "MissingProject",
                str(missing_project),
                "--allow-missing",
            ],
            allowed,
        )
        self.assertEqual(allowed.returncode, 0, msg=allowed_message)
        self.assertIn("path_exists: False", allowed.stdout)
        self.assertIn("registered path does not currently exist", allowed.stdout)
        self.assertNotIn("project-local config not found", allowed.stdout)

    def test_project_path_emitters_print_only_absolute_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            config_home = root_path / "xdg"
            outside = root_path / "outside"
            project_root = root_path / "Project With Spaces"
            working_dir = project_root / "work dir"
            outside.mkdir()
            working_dir.mkdir(parents=True)
            (project_root / ".taurworks").mkdir(exist_ok=True)
            (project_root / ".taurworks" / "config.toml").write_text(
                (
                    "schema_version = 1\n\n"
                    "[project]\n"
                    'name = "LogicalRoboticsHarness"\n\n'
                    "[paths]\n"
                    'working_dir = "work dir"\n'
                ),
                encoding="utf-8",
            )
            env = {"XDG_CONFIG_HOME": str(config_home), "HOME": str(root_path)}
            register = _run_cli(
                ["project", "register", "LogicalRoboticsHarness", str(project_root)],
                outside,
                env,
            )
            project_root_result = _run_cli(
                ["project", "root", "LogicalRoboticsHarness"], outside, env
            )
            project_working_result = _run_cli(
                ["project", "working", "LogicalRoboticsHarness"], outside, env
            )
            root_alias_result = _run_cli(
                ["root", "LogicalRoboticsHarness"], outside, env
            )
            working_alias_result = _run_cli(
                ["working", "LogicalRoboticsHarness"], outside, env
            )
            explicit_path_root_result = _run_cli(
                ["project", "root", str(working_dir)], outside, env
            )
            explicit_path_working_result = _run_cli(
                ["project", "working", str(working_dir)], outside, env
            )
            activate_result = _run_cli(
                ["project", "activate", "LogicalRoboticsHarness", "--print"],
                outside,
                env,
            )

        register_message = _failure_message(
            ["project", "register", "LogicalRoboticsHarness", str(project_root)],
            register,
        )
        self.assertEqual(register.returncode, 0, msg=register_message)
        for args, result, expected_path in [
            (
                ["project", "root", "LogicalRoboticsHarness"],
                project_root_result,
                project_root,
            ),
            (
                ["project", "working", "LogicalRoboticsHarness"],
                project_working_result,
                working_dir,
            ),
            (["root", "LogicalRoboticsHarness"], root_alias_result, project_root),
            (
                ["working", "LogicalRoboticsHarness"],
                working_alias_result,
                working_dir,
            ),
            (
                ["project", "root", str(working_dir)],
                explicit_path_root_result,
                project_root,
            ),
            (
                ["project", "working", str(working_dir)],
                explicit_path_working_result,
                working_dir,
            ),
        ]:
            failure_message = _failure_message(args, result)
            self.assertEqual(result.returncode, 0, msg=failure_message)
            self.assertEqual(result.stderr, "", msg=failure_message)
            self.assertTrue(result.stdout.endswith("\n"), msg=failure_message)
            stdout_lines = result.stdout.splitlines()
            self.assertEqual(len(stdout_lines), 1, msg=failure_message)
            emitted_path = pathlib.Path(stdout_lines[0])
            self.assertTrue(emitted_path.is_absolute(), msg=failure_message)
            assert_same_path(self, emitted_path, expected_path, msg=failure_message)

        self.assertEqual(project_root_result.stdout, root_alias_result.stdout)
        self.assertEqual(project_working_result.stdout, working_alias_result.stdout)
        activate_message = _failure_message(
            ["project", "activate", "LogicalRoboticsHarness", "--print"],
            activate_result,
        )
        self.assertEqual(activate_result.returncode, 0, msg=activate_message)
        self.assertIn("resolved_working_dir", activate_result.stdout)
        self.assertIn(str(working_dir), activate_result.stdout)

    def test_project_path_emitters_fail_quietly_on_unknown_project(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = pathlib.Path(temp_dir)
            env = {
                "XDG_CONFIG_HOME": str(root_path / "xdg"),
                "HOME": str(root_path),
            }
            result = _run_cli(["project", "root", "MissingProject"], root_path, env)
            alias_result = _run_cli(["working", "MissingProject"], root_path, env)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("taurworks project root:", result.stderr)
        self.assertIn("not found", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotEqual(alias_result.returncode, 0)
        self.assertEqual(alias_result.stdout, "")
        self.assertIn("taurworks working:", alias_result.stderr)
        self.assertIn("not found", alias_result.stderr)
        self.assertNotIn("taurworks project working:", alias_result.stderr)
        self.assertNotIn("Traceback", alias_result.stderr)


class ReverseDiscoveryCliTest(unittest.TestCase):
    """End-to-end discovery from inside a symlinked working_dir target.

    Layout: Workspace/Proj/.taurworks with `working_dir` a symlink to
    Tempspace/Proj/working_dir (which has a `sub/` directory).
    """

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = pathlib.Path(self._temp.name).resolve()
        self.workspace = self.root / "Workspace"
        self.workspace.mkdir()
        self.env = {
            "HOME": str(self.root),
            "XDG_CONFIG_HOME": str(self.root / "xdg"),
            "TAURWORKS_WORKSPACE": str(self.workspace),
        }
        self.project = self.workspace / "Proj"
        self.target = self.root / "Tempspace" / "Proj" / "working_dir"
        self.make_project(self.project, self.target)
        (self.target / "sub").mkdir()

    def make_project(
        self,
        project_root: pathlib.Path,
        target: pathlib.Path,
        working_dir: str = "working_dir",
    ) -> None:
        (project_root / ".taurworks").mkdir(parents=True)
        (project_root / ".taurworks" / "config.toml").write_text(
            (
                "schema_version = 1\n\n"
                f'[project]\nname = "{project_root.name}"\n\n'
                f'[paths]\nworking_dir = "{working_dir}"\n'
            ),
            encoding="utf-8",
        )
        target.mkdir(parents=True, exist_ok=True)
        link_name = working_dir.split("/")[0]
        if not (project_root / link_name).is_symlink():
            link_target = target
            for _extra in working_dir.split("/")[1:]:
                link_target = link_target.parent
            (project_root / link_name).symlink_to(link_target, target_is_directory=True)

    def make_ambiguous(self) -> pathlib.Path:
        other = self.workspace / "Other"
        (other / ".taurworks").mkdir(parents=True)
        (other / ".taurworks" / "config.toml").write_text(
            'schema_version = 1\n\n[project]\nname = "Other"\n\n'
            '[paths]\nworking_dir = "working_dir"\n',
            encoding="utf-8",
        )
        (other / "working_dir").symlink_to(self.target, target_is_directory=True)
        return other

    def run_cli(self, args: list[str], cwd: pathlib.Path):
        result = _run_cli(args, cwd, self.env)
        return result, _failure_message(args, result)

    def config_working_dir(self, project_root: pathlib.Path) -> str:
        config_text = (project_root / ".taurworks" / "config.toml").read_text(
            encoding="utf-8"
        )
        return tomllib.loads(config_text)["paths"]["working_dir"]

    # (a)
    def test_dev_where_finds_project_from_target_and_subdir(self):
        for cwd in (self.target, self.target / "sub"):
            with self.subTest(cwd=cwd):
                result, message = self.run_cli(["dev", "where"], cwd)
                self.assertEqual(result.returncode, 0, msg=message)
                fields = parse_cli_fields(result.stdout)
                assert_same_path(self, fields["project_root"], self.project)
                self.assertEqual(
                    "working_dir_reverse_lookup", fields["resolved_by"], msg=message
                )
                assert_same_path(self, fields["resolved_working_dir"], self.target)

    # (b), plus `project where`
    def test_activate_print_and_project_where_without_target(self):
        result, message = self.run_cli(
            ["project", "activate", "--print"], self.target / "sub"
        )
        self.assertEqual(result.returncode, 0, msg=message)
        fields = parse_cli_fields(result.stdout)
        assert_same_path(self, fields["project_root"], self.project)
        self.assertEqual("working_dir_reverse_lookup", fields["resolved_by"])
        assert_same_path(self, fields["resolved_working_dir"], self.target)

        result, message = self.run_cli(["project", "where"], self.target / "sub")
        self.assertEqual(result.returncode, 0, msg=message)
        fields = parse_cli_fields(result.stdout)
        assert_same_path(self, fields["project_root_candidate"], self.project)
        self.assertIn("working_dir reverse lookup (project Proj", result.stdout)

    # (c)
    def test_working_dir_set_maps_through_the_link(self):
        result, message = self.run_cli(["project", "working-dir", "set"], self.target)
        self.assertEqual(result.returncode, 0, msg=message)
        self.assertEqual("working_dir", self.config_working_dir(self.project))

        result, message = self.run_cli(
            ["project", "working-dir", "set"], self.target / "sub"
        )
        self.assertEqual(result.returncode, 0, msg=message)
        self.assertEqual("working_dir/sub", self.config_working_dir(self.project))

        result, message = self.run_cli(
            ["project", "working-dir", "set", ".."], self.target / "sub"
        )
        self.assertEqual(result.returncode, 0, msg=message)
        self.assertEqual("working_dir", self.config_working_dir(self.project))

        result, message = self.run_cli(
            ["project", "working-dir", "set", ".."], self.target
        )
        self.assertNotEqual(result.returncode, 0, msg=message)
        self.assertIn("past the symlinked working_dir component", result.stdout)
        self.assertEqual("working_dir", self.config_working_dir(self.project))

    # (c), nested configured value where only the first component is a link
    def test_working_dir_set_boundary_is_last_symlink_component(self):
        nested = self.workspace / "Nested"
        nested_target = self.root / "Tempspace" / "Nested" / "link" / "sub"
        self.make_project(nested, nested_target, working_dir="link/sub")
        result, message = self.run_cli(["dev", "where"], nested_target)
        self.assertEqual(result.returncode, 0, msg=message)
        assert_same_path(self, parse_cli_fields(result.stdout)["project_root"], nested)

        result, message = self.run_cli(
            ["project", "working-dir", "set", ".."], nested_target
        )
        self.assertEqual(result.returncode, 0, msg=message)
        self.assertEqual("link", self.config_working_dir(nested))

        # Restore working_dir = "link/sub": from the configured target,
        # `../..` would remove the `link` symlink component itself.
        result, message = self.run_cli(["project", "working-dir", "set"], nested_target)
        self.assertEqual(result.returncode, 0, msg=message)
        self.assertEqual("link/sub", self.config_working_dir(nested))
        result, message = self.run_cli(
            ["project", "working-dir", "set", "../.."], nested_target
        )
        self.assertNotEqual(result.returncode, 0, msg=message)
        self.assertIn("past the symlinked working_dir component", result.stdout)
        self.assertEqual("link/sub", self.config_working_dir(nested))
        result, message = self.run_cli(
            ["project", "working-dir", "set", ".."], nested_target
        )
        self.assertEqual(result.returncode, 0, msg=message)

        # The stored value is now `link`, whose target is the link root.
        result, message = self.run_cli(
            ["project", "working-dir", "set", ".."], nested_target.parent
        )
        self.assertNotEqual(result.returncode, 0, msg=message)
        self.assertIn("past the symlinked working_dir component", result.stdout)

    # (i)
    def test_path_emitters_resolve_dot_through_reverse_lookup(self):
        cwd = self.target / "sub"
        for args, expected in (
            (["project", "working", "."], self.target),
            (["working", "."], self.target),
            (["project", "root", "."], self.project),
            (["root", "."], self.project),
        ):
            with self.subTest(args=args):
                result, message = self.run_cli(args, cwd)
                self.assertEqual(result.returncode, 0, msg=message)
                assert_same_path(self, result.stdout.strip(), expected)

        result, message = self.run_cli(["project", "working-dir", "show", "."], cwd)
        self.assertEqual(result.returncode, 0, msg=message)
        assert_same_path(
            self, parse_cli_fields(result.stdout)["project_root"], self.project
        )

    # (i): activate's explicit path targets are unchanged
    def test_activate_dot_from_physical_subdir_is_unchanged(self):
        physical_sub = self.project / "docs"
        physical_sub.mkdir()
        result, message = self.run_cli(
            ["project", "activate", ".", "--print"], physical_sub
        )
        fields = parse_cli_fields(result.stdout)
        assert_same_path(self, fields["project_root"], physical_sub)
        self.assertEqual("existing_path", fields["resolved_by"], msg=message)

    # (m)
    def test_working_dir_show_name_uses_discovered_current_project(self):
        result, message = self.run_cli(
            ["project", "working-dir", "show", "Proj"], self.target / "sub"
        )
        self.assertEqual(result.returncode, 0, msg=message)
        fields = parse_cli_fields(result.stdout)
        assert_same_path(self, fields["project_root"], self.project)
        self.assertEqual("current_project_name", fields["resolved_by"])
        self.assertIn("working_dir: working_dir", result.stdout)

    # (m), second half: `project create`'s nested-name guard is unchanged
    # (physical walk only), so it does not fire from the external tree.
    def test_project_create_nested_name_guard_still_physical_only(self):
        inside, message = self.run_cli(
            ["project", "create", "Proj", "--local"], self.project
        )
        self.assertNotEqual(inside.returncode, 0, msg=message)
        external, message = self.run_cli(
            ["project", "create", "Proj", "--local"], self.target
        )
        self.assertEqual(external.returncode, 0, msg=message)
        self.assertTrue((self.target / "Proj" / ".taurworks").is_dir())

    def test_dev_test_in_nested_worktree_runs_the_worktree_script(self):
        # A `git worktree` inside the external working_dir target must run its
        # own scripts/test, not the main checkout's (regression vs. master,
        # where the project was not found and the git root won).
        marker_main = self.root / "ran-main"
        marker_wt = self.root / "ran-worktree"
        (self.target / ".git").mkdir()
        main_script = self.target / "scripts" / "test"
        main_script.parent.mkdir()
        main_script.write_text(f'#!/bin/sh\ntouch "{marker_main}"\n', encoding="utf-8")
        main_script.chmod(0o755)
        worktree = self.target / ".wt" / "feature"
        (worktree / "scripts").mkdir(parents=True)
        admin = self.target / ".git" / "worktrees" / "feature"
        admin.mkdir(parents=True)
        (admin / "commondir").write_text("../..\n", encoding="utf-8")
        (worktree / ".git").write_text(f"gitdir: {admin}\n", encoding="utf-8")
        wt_script = worktree / "scripts" / "test"
        wt_script.write_text(f'#!/bin/sh\ntouch "{marker_wt}"\n', encoding="utf-8")
        wt_script.chmod(0o755)

        result, message = self.run_cli(["dev", "test"], worktree)
        self.assertEqual(result.returncode, 0, msg=message)
        self.assertTrue(marker_wt.exists(), msg=message)
        self.assertFalse(marker_main.exists(), msg=message)

        result, message = self.run_cli(["dev", "where"], worktree)
        fields = parse_cli_fields(result.stdout)
        assert_same_path(self, fields["project_root"], self.project)
        assert_same_path(self, fields["work_directory_guess"], worktree)

        # From the main checkout itself, the working_dir is still used.
        result, message = self.run_cli(["dev", "test"], self.target)
        self.assertEqual(result.returncode, 0, msg=message)
        self.assertTrue(marker_main.exists(), msg=message)

    def test_dev_linked_worktree_rule_in_plain_project(self):
        # (n)-(p): in a physically discovered project, only a linked
        # `git worktree` nested in the working_dir becomes the work directory;
        # a submodule, an independent nested clone, and a malformed .git file
        # keep the working_dir (parity with master).
        plain = self.workspace / "Plain"
        (plain / ".taurworks").mkdir(parents=True)
        (plain / ".taurworks" / "config.toml").write_text(
            'schema_version = 1\n\n[project]\nname = "Plain"\n\n'
            '[paths]\nworking_dir = "repo"\n',
            encoding="utf-8",
        )
        repo = plain / "repo"
        (repo / ".git").mkdir(parents=True)
        markers = self.root / "markers"
        markers.mkdir()

        def add_checkout(path: pathlib.Path, label: str) -> None:
            script = path / "scripts" / "test"
            script.parent.mkdir(parents=True)
            script.write_text(
                f'#!/bin/sh\ntouch "{markers / label}"\n', encoding="utf-8"
            )
            script.chmod(0o755)

        add_checkout(repo, "main")
        admin = repo / ".git" / "worktrees" / "feature"
        admin.mkdir(parents=True)
        (admin / "commondir").write_text("../..\n", encoding="utf-8")
        (repo / ".git" / "modules" / "lib").mkdir(parents=True)
        (repo / ".git" / "modules" / "worktrees" / "trap").mkdir(parents=True)
        cases = {
            "worktree": f"gitdir: {admin}\n",
            "submodule": "gitdir: ../.git/modules/lib\n",
            "trap": "gitdir: ../.git/modules/worktrees/trap\n",
            "malformed": "not a gitdir line\n",
        }
        for label, git_file in cases.items():
            checkout = repo / label
            checkout.mkdir()
            (checkout / ".git").write_text(git_file, encoding="utf-8")
            add_checkout(checkout, label)
        clone = repo / "clone"
        (clone / ".git").mkdir(parents=True)
        add_checkout(clone, "clone")

        expected = {
            ".": "main",
            "worktree": "worktree",
            "submodule": "main",
            "trap": "main",
            "malformed": "main",
            "clone": "main",
        }
        for label, ran in expected.items():
            with self.subTest(checkout=label):
                for marker in markers.iterdir():
                    marker.unlink()
                cwd = repo if label == "." else repo / label
                result, message = self.run_cli(["dev", "test"], cwd)
                self.assertEqual(result.returncode, 0, msg=message)
                self.assertEqual(
                    [ran], sorted(m.name for m in markers.iterdir()), msg=message
                )
                where, message = self.run_cli(["dev", "where"], cwd)
                fields = parse_cli_fields(where.stdout)
                self.assertEqual("physical_walk", fields["resolved_by"], msg=message)
                assert_same_path(
                    self,
                    fields["work_directory_guess"],
                    cwd if ran == "worktree" else repo,
                )

    def test_non_utf8_global_config_does_not_crash_dev_where(self):
        config_path = self.root / "xdg" / "taurworks" / "config.toml"
        config_path.parent.mkdir(parents=True)
        config_path.write_bytes(b'schema_version = 1\nname = "\xff"\n')
        outside = self.root / "outside"
        outside.mkdir()
        result, message = self.run_cli(["dev", "where"], outside)
        self.assertEqual(result.returncode, 0, msg=message)
        self.assertNotIn("Traceback", result.stderr, msg=message)
        self.assertIn("project_root: unresolved", result.stdout)

    # (j)
    def test_ambiguous_no_target_commands_say_rerun_from_project_root(self):
        self.make_ambiguous()
        for args in (
            ["dev", "where"],
            ["dev", "status"],
            ["project", "where"],
            ["project", "working-dir", "set"],
        ):
            with self.subTest(args=args):
                result, message = self.run_cli(args, self.target)
                self.assertIn("rerun from the chosen project_root", result.stdout)
                self.assertIn(str(self.project), result.stdout, msg=message)
                self.assertNotEqual(result.returncode, 0, msg=message)
                # Only `working-dir set` takes a DIR, so only it mentions one.
                mentions_dir = "passing DIR relative to that project_root"
                if args[-1] == "set":
                    self.assertIn(mentions_dir, result.stdout, msg=message)
                else:
                    self.assertNotIn(mentions_dir, result.stdout, msg=message)
                    self.assertNotIn("working-dir set", result.stdout, msg=message)

    # (j): no script fallback on ambiguity
    def test_ambiguous_dev_test_refuses_script_fallback(self):
        self.make_ambiguous()
        marker = self.root / "ran"
        script = self.target / "scripts" / "test"
        script.parent.mkdir()
        script.write_text(f'#!/bin/sh\ntouch "{marker}"\n', encoding="utf-8")
        script.chmod(0o755)
        result, message = self.run_cli(["dev", "test"], self.target)
        self.assertNotEqual(result.returncode, 0, msg=message)
        self.assertIn("will not guess", result.stderr, msg=message)
        self.assertFalse(marker.exists(), msg=message)

    # (k)
    def test_ambiguous_activation_resolution_says_pass_a_target(self):
        self.make_ambiguous()
        for args in (
            ["project", "activate", "--print"],
            ["project", "env", "show"],
        ):
            with self.subTest(args=args):
                result, message = self.run_cli(args, self.target)
                self.assertNotEqual(result.returncode, 0, msg=message)
                self.assertIn("pass the project name", result.stdout, msg=message)
                self.assertNotIn("Traceback", result.stderr)

    # (l)
    def test_ambiguous_explicit_path_fails_instead_of_falling_back(self):
        self.make_ambiguous()
        result, message = self.run_cli(["project", "working", "."], self.target)
        self.assertNotEqual(result.returncode, 0, msg=message)
        self.assertEqual("", result.stdout, msg=message)
        self.assertIn("will not guess", result.stderr, msg=message)

        result, message = self.run_cli(["project", "working-dir", "show"], self.target)
        self.assertNotEqual(result.returncode, 0, msg=message)
        self.assertIn("pass the path to the chosen project_root", result.stdout)

    # Implementer note: an ambiguous cwd does not block an explicit target.
    def test_ambiguous_cwd_still_honours_explicit_targets(self):
        self.make_ambiguous()
        result, message = self.run_cli(
            ["project", "working", str(self.project)], self.target
        )
        self.assertEqual(result.returncode, 0, msg=message)
        assert_same_path(self, result.stdout.strip(), self.target)
        result, message = self.run_cli(
            ["project", "activate", "Proj", "--print"], self.target
        )
        self.assertEqual(result.returncode, 0, msg=message)
        assert_same_path(
            self, parse_cli_fields(result.stdout)["project_root"], self.project
        )


# A file name holding the byte 0xFF is not valid UTF-8. Python represents the
# byte as the lone surrogate U+DCFF, which a strict UTF-8 stream cannot encode.
NON_UTF8_NAME = "sub\udcff"
NON_UTF8_PATH = "/x/sub\udcff"
NON_UTF8_PATH_BYTES = b"/x/sub\xff"
NON_UTF8_PATH_ESCAPED = b"/x/sub\\udcff"


def _run_cli_bytes(
    args: list[str],
    cwd: pathlib.Path,
    env_overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run the CLI with strict UTF-8 output streams and capture raw bytes.

    `utf-8:strict` is what a UTF-8 locale gives a process by default, and is
    the setting under which an unencodable character used to raise.
    """
    overrides = {"PYTHONIOENCODING": "utf-8:strict"}
    if env_overrides is not None:
        overrides.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-m", "taurworks.cli", *args],
        cwd=cwd,
        capture_output=True,
        check=False,
        timeout=10,
        env=_subprocess_env(overrides),
    )


class _CapturedStreams:
    """Replace stdout and stderr with strict UTF-8 text streams over bytes."""

    def __init__(self, errors: str = "strict", encoding: str = "utf-8"):
        self._errors = errors
        self._encoding = encoding

    def __enter__(self):
        self._stdout_bytes = io.BytesIO()
        self._stderr_bytes = io.BytesIO()
        self.stdout = io.TextIOWrapper(
            self._stdout_bytes, encoding=self._encoding, errors=self._errors
        )
        self.stderr = io.TextIOWrapper(
            self._stderr_bytes, encoding=self._encoding, errors=self._errors
        )
        self._patches = [
            mock.patch.object(sys, "stdout", self.stdout),
            mock.patch.object(sys, "stderr", self.stderr),
        ]
        for patch in self._patches:
            patch.start()
        return self

    def __exit__(self, *exc_info):
        for patch in self._patches:
            patch.stop()
        return False

    def stdout_bytes(self) -> bytes:
        self.stdout.flush()
        return self._stdout_bytes.getvalue()

    def stderr_bytes(self) -> bytes:
        self.stderr.flush()
        return self._stderr_bytes.getvalue()


class NonUtf8OutputCliTest(unittest.TestCase):
    def test_strict_stream_refuses_the_test_path(self):
        # Guards the tests below: without the CLI's handling, this is the crash.
        stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with self.assertRaises(UnicodeEncodeError):
            stream.write(NON_UTF8_PATH)
            stream.flush()

    def test_root_and_working_print_original_bytes(self):
        for argv in (
            ["root", "x"],
            ["working", "x"],
            ["project", "root", "x"],
            ["project", "working", "x"],
        ):
            with (
                self.subTest(argv=argv),
                mock.patch.object(
                    project_resolution,
                    "gather_project_path_diagnostics",
                    return_value={"ok": True, "path": NON_UTF8_PATH},
                ),
                _CapturedStreams() as streams,
            ):
                cli.main(argv)
                self.assertEqual(streams.stdout_bytes(), NON_UTF8_PATH_BYTES + b"\n")
                # Later output on the same stream is readable again.
                self.assertEqual(streams.stdout.errors, "backslashreplace")

    def test_root_failure_message_is_escaped_on_stderr(self):
        with (
            mock.patch.object(
                project_resolution,
                "gather_project_path_diagnostics",
                return_value={"ok": False},
            ),
            mock.patch.object(
                project_resolution,
                "format_project_path_error",
                return_value=f"no project at {NON_UTF8_PATH}",
            ),
            _CapturedStreams() as streams,
        ):
            with self.assertRaises(SystemExit) as raised:
                cli.main(["root", "x"])
            self.assertEqual(raised.exception.code, 1)
            self.assertEqual(streams.stdout_bytes(), b"")
            self.assertEqual(
                streams.stderr_bytes(),
                b"no project at " + NON_UTF8_PATH_ESCAPED + b"\n",
            )

    def test_activate_shell_prints_original_bytes(self):
        shell_text = f"TAURWORKS_ACTIVATION_WORKING_DIR='{NON_UTF8_PATH}'"
        with (
            mock.patch.object(
                project_resolution,
                "gather_project_activate_print_diagnostics",
                return_value={"ok": True},
            ),
            mock.patch.object(
                project_resolution,
                "format_project_activate_shell_output",
                return_value=shell_text,
            ),
            _CapturedStreams() as streams,
        ):
            cli.main(["project", "activate", "x", "--shell"])
            self.assertEqual(
                streams.stdout_bytes(),
                b"TAURWORKS_ACTIVATION_WORKING_DIR='" + NON_UTF8_PATH_BYTES + b"'\n",
            )

    def test_activate_print_escapes_for_reading(self):
        with (
            mock.patch.object(
                project_resolution,
                "gather_project_activate_print_diagnostics",
                return_value={"ok": True},
            ),
            mock.patch.object(
                project_resolution,
                "format_project_activate_print_output",
                return_value=f"working_dir: {NON_UTF8_PATH}",
            ),
            _CapturedStreams() as streams,
        ):
            cli.main(["project", "activate", "x", "--print"])
            self.assertEqual(
                streams.stdout_bytes(),
                b"working_dir: " + NON_UTF8_PATH_ESCAPED + b"\n",
            )

    def test_stream_that_already_tolerates_such_bytes_keeps_its_handler(self):
        # The C locale and PYTHONIOENCODING=...:surrogateescape give streams
        # that already write the original bytes; that must not get worse.
        with (
            mock.patch.object(
                project_resolution,
                "gather_project_activate_print_diagnostics",
                return_value={"ok": True},
            ),
            mock.patch.object(
                project_resolution,
                "format_project_activate_print_output",
                return_value=f"working_dir: {NON_UTF8_PATH}",
            ),
            mock.patch.object(
                project_resolution,
                "gather_project_path_diagnostics",
                return_value={"ok": True, "path": NON_UTF8_PATH},
            ),
            _CapturedStreams(errors="surrogateescape") as streams,
        ):
            cli.main(["project", "activate", "x", "--print"])
            cli.main(["root", "x"])
            self.assertEqual(
                streams.stdout_bytes(),
                b"working_dir: "
                + NON_UTF8_PATH_BYTES
                + b"\n"
                + NON_UTF8_PATH_BYTES
                + b"\n",
            )
            self.assertEqual(streams.stdout.errors, "surrogateescape")
            self.assertEqual(streams.stderr.errors, "surrogateescape")

    def test_shell_quoting_holds_for_a_non_utf8_value(self):
        import shlex

        self.assertEqual(shlex.quote(NON_UTF8_PATH), f"'{NON_UTF8_PATH}'")

    def test_streams_that_cannot_be_reconfigured_are_left_alone(self):
        class Refusing:
            def reconfigure(self, **kwargs):
                raise ValueError("closed")

        cli._set_stream_error_handler(io.StringIO(), "backslashreplace")
        cli._set_stream_error_handler(Refusing(), "backslashreplace")
        with (
            mock.patch.object(sys, "stdout", io.StringIO()) as stdout,
            mock.patch.object(
                project_resolution,
                "gather_project_path_diagnostics",
                return_value={"ok": True, "path": "/x/plain"},
            ),
        ):
            cli.main(["root", "x"])
            self.assertEqual(stdout.getvalue(), "/x/plain\n")

    def test_command_printing_a_non_utf8_argument_does_not_crash(self):
        # The reproduction from the backlog entry: the refusal names the
        # argument, and printing it used to raise UnicodeEncodeError.
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = pathlib.Path(temp_dir) / "P"
            (project_root / ".taurworks").mkdir(parents=True)
            (project_root / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "P"\n', encoding="utf-8"
            )
            result = _run_cli_bytes(
                ["project", "working-dir", "set", NON_UTF8_NAME], project_root
            )
        output = result.stdout + result.stderr
        self.assertNotIn(b"Traceback", output)
        self.assertNotIn(b"UnicodeEncodeError", output)
        self.assertEqual(result.returncode, 1, output)
        self.assertIn(b"sub\\udcff", output)

    def test_legacy_create_and_refresh_reject_a_non_utf8_name(self):
        for command in ("create", "refresh"):
            with self.subTest(command), tempfile.TemporaryDirectory() as temp_dir:
                workspace = pathlib.Path(temp_dir) / "ws"
                result = _run_cli_bytes(
                    [command, "bad\udcff"],
                    pathlib.Path(temp_dir),
                    {"TAURWORKS_WORKSPACE": str(workspace)},
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertNotIn(b"Traceback", result.stderr)
                self.assertIn(b"'bad\\udcff' is not valid UTF-8", result.stderr)
                self.assertIn(b"Nothing was created", result.stderr)
                # Not even the workspace directory was made.
                self.assertFalse(workspace.exists())

    def test_non_ascii_path_is_printed_on_an_ascii_only_stdout(self):
        # stdout that cannot encode the path as text still gets its bytes.
        path = "/x/pr\u00f3j"
        shell_text = f"TAURWORKS_ACTIVATION_WORKING_DIR='{path}'"
        with (
            mock.patch.object(
                project_resolution,
                "gather_project_path_diagnostics",
                return_value={"ok": True, "path": path},
            ),
            mock.patch.object(
                project_resolution,
                "gather_project_activate_print_diagnostics",
                return_value={"ok": True},
            ),
            mock.patch.object(
                project_resolution,
                "format_project_activate_shell_output",
                return_value=shell_text,
            ),
            _CapturedStreams(encoding="ascii") as streams,
        ):
            cli.main(["root", "x"])
            cli.main(["project", "activate", "x", "--shell"])
            self.assertEqual(
                streams.stdout_bytes(),
                os.fsencode(path) + b"\n" + os.fsencode(shell_text) + b"\n",
            )

    def test_exact_output_keeps_its_place_after_earlier_text_output(self):
        with (
            mock.patch.object(
                project_resolution,
                "gather_project_path_diagnostics",
                return_value={"ok": True, "path": NON_UTF8_PATH},
            ),
            _CapturedStreams() as streams,
        ):
            print("first")
            cli.main(["root", "x"])
            print("last")
            self.assertEqual(
                streams.stdout_bytes(),
                b"first\n" + NON_UTF8_PATH_BYTES + b"\nlast\n",
            )

    def test_non_ascii_project_root_prints_under_ascii_stdout_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = pathlib.Path(os.path.realpath(temp_dir)) / "pr\u00f3j"
            try:
                (project_root / ".taurworks").mkdir(parents=True)
            except (OSError, UnicodeEncodeError) as error:
                self.skipTest(f"filesystem refuses a non-ASCII name: {error}")
            (project_root / ".taurworks" / "config.toml").write_text(
                'schema_version = 1\n\n[project]\nname = "P"\n', encoding="utf-8"
            )
            result = _run_cli_bytes(
                ["project", "root", str(project_root)],
                project_root,
                {"PYTHONIOENCODING": "ascii:strict"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, os.fsencode(str(project_root)) + b"\n")

    def test_file_system_refusal_is_reported_without_a_traceback(self):
        # macOS refuses a non-UTF-8 directory name with EILSEQ; any refusal by
        # the file system while scaffolding takes the same path.
        refusal = OSError(errno.EILSEQ, "Illegal byte sequence")
        for argv in (
            ["project", "create", "--local", "bad\udcff"],
            ["project", "refresh", "bad\udcff"],
        ):
            with (
                self.subTest(argv=argv),
                tempfile.TemporaryDirectory() as temp_dir,
                mock.patch.object(
                    project_internals,
                    "scaffold_project_metadata",
                    side_effect=refusal,
                ),
                _CapturedStreams() as streams,
            ):
                previous = os.getcwd()
                os.chdir(temp_dir)
                try:
                    with self.assertRaises(SystemExit) as raised:
                        cli.main(argv)
                finally:
                    os.chdir(previous)
                self.assertEqual(raised.exception.code, 1)
                self.assertEqual(streams.stdout_bytes(), b"")
                error = streams.stderr_bytes()
                self.assertIn(b"Error: Could not set up the project at ", error)
                self.assertIn(b"bad\\udcff: Illegal byte sequence.\n", error)


class SetupFailureCliTest(unittest.TestCase):
    """A refusal by the file system is one error line, not a traceback."""

    def setUp(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp_dir = pathlib.Path(os.path.realpath(temp.name))
        self.read_only = self.temp_dir / "locked"
        self.read_only.mkdir()
        self.read_only.chmod(0o555)
        self.addCleanup(self.read_only.chmod, 0o755)
        probe = self.read_only / "probe"
        try:
            probe.mkdir()
        except OSError:
            return
        self.skipTest("file system does not enforce directory permissions")

    def assert_reported(self, result, target):
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertNotIn(b"Traceback", output)
        self.assertIn(
            b"Could not set up the project at " + os.fsencode(str(target)),
            result.stderr,
        )
        self.assertIn(b"Permission denied", result.stderr)
        self.assertIn(b"Nothing was created.", result.stderr)
        self.assertEqual(list(self.read_only.iterdir()), [])

    def test_project_create_and_refresh_in_a_read_only_directory(self):
        for args in (
            ["project", "create", "--local", "New"],
            ["project", "refresh", "New"],
        ):
            with self.subTest(args=args):
                result = _run_cli_bytes(args, self.read_only)
                self.assert_reported(result, self.read_only / "New")

    def test_legacy_create_and_refresh_in_a_read_only_workspace(self):
        for command in ("create", "refresh"):
            with self.subTest(command):
                result = _run_cli_bytes(
                    [command, "New"],
                    self.temp_dir,
                    {"TAURWORKS_WORKSPACE": str(self.read_only)},
                )
                self.assert_reported(result, self.read_only / "New")


class NonUtf8PathEndToEndTest(unittest.TestCase):
    """Runs only where the filesystem accepts a non-UTF-8 name (not macOS)."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp_dir = pathlib.Path(temp.name)
        base = os.fsencode(os.path.realpath(temp.name))
        self.root_bytes = os.path.join(base, b"proj\xff")
        try:
            os.mkdir(self.root_bytes)
        except OSError as error:
            self.skipTest(f"filesystem refuses a non-UTF-8 directory name: {error}")
        metadata = os.path.join(self.root_bytes, b".taurworks")
        os.mkdir(metadata)
        with open(os.path.join(metadata, b"config.toml"), "w", encoding="utf-8") as f:
            f.write('schema_version = 1\n\n[project]\nname = "P"\n')
        self.root_arg = os.fsdecode(self.root_bytes)

    def test_root_and_working_print_the_real_path(self):
        for command in ("root", "working"):
            with self.subTest(command):
                result = _run_cli_bytes([command, self.root_arg], self.temp_dir)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, self.root_bytes + b"\n")

    def test_activate_print_is_readable_and_does_not_crash(self):
        result = _run_cli_bytes(
            ["project", "activate", self.root_arg, "--print"], self.temp_dir
        )
        self.assertNotIn(b"Traceback", result.stdout + result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"proj\\udcff", result.stdout)
        self.assertNotIn(b"proj\xff", result.stdout)

    def test_activate_shell_output_leads_the_shell_to_the_real_directory(self):
        result = _run_cli_bytes(
            ["project", "activate", self.root_arg, "--shell"], self.temp_dir
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(self.root_bytes, result.stdout)
        self.assertNotIn(b"\\udcff", result.stdout)
        script = (
            b'eval "$(cat)" && ' b'cd "$TAURWORKS_ACTIVATION_WORKING_DIR" && pwd -P'
        )
        shell = subprocess.run(
            ["bash", "-c", script],
            input=result.stdout,
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(shell.returncode, 0, shell.stderr)
        self.assertEqual(shell.stdout, self.root_bytes + b"\n")


if __name__ == "__main__":
    unittest.main()
