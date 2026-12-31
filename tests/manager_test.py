import contextlib
import io
import os
import pathlib
import shlex
import subprocess
import tempfile
import unittest
import unittest.mock

from taurworks import manager
from taurworks import project_internals


class ManagerModuleTest(unittest.TestCase):
    def test_camel_to_snake(self):
        self.assertEqual(manager.camel_to_snake("ProjectName"), "project_name")

    def _write_project(self, workspace, name, config_text=None):
        project_dir = pathlib.Path(workspace) / name
        project_dir.mkdir()
        if config_text is not None:
            metadata_dir = project_dir / ".taurworks"
            metadata_dir.mkdir()
            (metadata_dir / "config.toml").write_text(config_text, encoding="utf-8")
        return project_dir

    def _list_project_details(self, workspace, conda_envs, registered=()):
        with (
            unittest.mock.patch.object(
                manager, "workspace_path", return_value=pathlib.Path(workspace)
            ),
            unittest.mock.patch.object(
                manager,
                "_registered_projects_from_config",
                return_value=list(registered),
            ),
            unittest.mock.patch.object(
                manager, "get_conda_environments", return_value=set(conda_envs)
            ) as get_conda_environments,
            contextlib.redirect_stdout(io.StringIO()) as stdout,
        ):
            manager.list_projects(show_details=True)
        return stdout.getvalue(), get_conda_environments

    @staticmethod
    def _environment_config(name, environment_name):
        return (
            "schema_version = 1\n\n"
            f'[project]\nname = "{name}"\n\n'
            "[activation.environment]\n"
            f'type = "conda"\nname = "{environment_name}"\n'
        )

    def test_list_projects_details_reports_configured_environment_exists(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            self._write_project(
                temp_dir, "Alpha", self._environment_config("Alpha", "alpha-env")
            )
            output, get_conda_environments = self._list_project_details(
                temp_dir, {"alpha-env"}
            )
        self.assertIn("Conda Env: alpha-env (exists)", output)
        self.assertNotIn("active", output)
        get_conda_environments.assert_called_once_with()

    def test_list_projects_details_reports_configured_environment_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            self._write_project(
                temp_dir, "Alpha", self._environment_config("Alpha", "alpha-env")
            )
            # An environment named after the project must not count.
            output, _ = self._list_project_details(temp_dir, {"Alpha"})
        self.assertIn("Conda Env: alpha-env (missing)", output)

    def test_list_projects_details_ignores_same_named_env_when_none_configured(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            self._write_project(
                temp_dir,
                "Alpha",
                'schema_version = 1\n\n[project]\nname = "Alpha"\n',
            )
            self._write_project(temp_dir, "Bare")
            output, get_conda_environments = self._list_project_details(
                temp_dir, {"Alpha", "Bare"}
            )
        self.assertEqual(output.count("Conda Env: none configured"), 2)
        self.assertNotIn("Conda Env Exists", output)
        # Nothing names an environment, so `conda env list` is never run.
        get_conda_environments.assert_not_called()

    def test_list_projects_details_reports_invalid_environment_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            self._write_project(
                temp_dir,
                "Broken",
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "Broken"\n\n'
                    '[activation.environment]\ntype = "venv"\nname = "x"\n'
                ),
            )
            self._write_project(temp_dir, "Unparseable", "this is not toml = = =\n")
            self._write_project(
                temp_dir, "Good", self._environment_config("Good", "good-env")
            )
            output, _ = self._list_project_details(temp_dir, {"good-env"})
        self.assertIn(
            "Conda Env: invalid config (unsupported activation environment type",
            output,
        )
        self.assertEqual(output.count("Conda Env: invalid config ("), 2)
        # One unreadable project does not stop the rest of the listing.
        self.assertIn("Conda Env: good-env (exists)", output)

    def test_list_projects_details_uses_project_path_not_listed_name(self):
        with (
            tempfile.TemporaryDirectory() as workspace_dir,
            tempfile.TemporaryDirectory() as elsewhere_dir,
        ):
            project_dir = self._write_project(
                elsewhere_dir, "Real", self._environment_config("Real", "real-env")
            )
            output, _ = self._list_project_details(
                workspace_dir,
                {"real-env"},
                registered=[{"name": "Other", "path": str(project_dir)}],
            )
        self.assertIn("- Other", output)
        self.assertIn("Conda Env: real-env (exists)", output)

    def test_configured_conda_environment_reads_only_project_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            configured = self._write_project(
                temp_dir, "Alpha", self._environment_config("Alpha", "alpha-env")
            )
            bare = self._write_project(temp_dir, "Bare")
            with unittest.mock.patch.object(manager.subprocess, "run") as run:
                self.assertEqual(
                    manager.configured_conda_environment(configured),
                    ("alpha-env", None),
                )
                self.assertEqual(
                    manager.configured_conda_environment(bare), (None, None)
                )
            run.assert_not_called()

    def test_get_directory_info_counts_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / "a.txt").write_text("a", encoding="utf-8")
            nested = root / "nested"
            nested.mkdir()
            (nested / "b.txt").write_text("bc", encoding="utf-8")
            size, count = manager.get_directory_info(str(root))
        self.assertEqual(count, 2)
        self.assertGreaterEqual(size, 3)

    # Each way `conda env list` can fail, with text its message must contain.
    CONDA_FAILURES = (
        (
            "timeout",
            subprocess.TimeoutExpired(["conda", "env", "list"], 2),
            "`conda env list` timed out after 2 seconds",
        ),
        (
            "not found",
            FileNotFoundError(2, "No such file or directory", "conda"),
            "No such file or directory",
        ),
        (
            "non-zero exit",
            subprocess.CalledProcessError(
                1, ["conda", "env", "list"], stderr="noise\nCondaError: broken\n"
            ),
            "`conda env list` exited with status 1: CondaError: broken",
        ),
    )

    def test_get_conda_environments_reports_exit_status_without_stderr(self):
        failure = subprocess.CalledProcessError(3, ["conda", "env", "list"])
        with (
            unittest.mock.patch.object(manager.subprocess, "run", side_effect=failure),
            self.assertRaises(manager.CondaUnavailableError) as raised,
        ):
            manager.get_conda_environments()
        self.assertEqual(str(raised.exception), "`conda env list` exited with status 3")

    def test_get_conda_environments_timeout_message_uses_given_timeout(self):
        failure = subprocess.TimeoutExpired(["conda", "env", "list"], 30)
        with (
            unittest.mock.patch.object(
                manager.subprocess, "run", side_effect=failure
            ) as run_mock,
            self.assertRaises(manager.CondaUnavailableError) as raised,
        ):
            manager.get_conda_environments(timeout=30)
        self.assertIn("timed out after 30 seconds", str(raised.exception))
        self.assertEqual(run_mock.call_args.kwargs["timeout"], 30)

    def test_get_conda_environments_parses_names(self):
        result = unittest.mock.Mock(
            stdout=(
                "# conda environments:\n#\n"
                "base                 * /opt/conda\n"
                "alpha-env              /opt/conda/envs/alpha-env\n\n"
            )
        )
        with unittest.mock.patch.object(manager.subprocess, "run", return_value=result):
            self.assertEqual(manager.get_conda_environments(), {"base", "alpha-env"})

    def test_get_conda_environments_empty_set_means_no_environments(self):
        result = unittest.mock.Mock(stdout="# conda environments:\n#\n")
        with unittest.mock.patch.object(manager.subprocess, "run", return_value=result):
            self.assertEqual(manager.get_conda_environments(), set())

    def test_get_conda_environments_raises_when_conda_cannot_be_queried(self):
        for label, failure, expected in self.CONDA_FAILURES:
            with self.subTest(label):
                stdout = io.StringIO()
                with (
                    contextlib.redirect_stdout(stdout),
                    unittest.mock.patch.object(
                        manager.subprocess, "run", side_effect=failure
                    ),
                    self.assertRaises(manager.CondaUnavailableError) as raised,
                ):
                    manager.get_conda_environments()
                self.assertIn(expected, str(raised.exception))
                # Reporting is the caller's job.
                self.assertEqual(stdout.getvalue(), "")

    def test_list_projects_details_reports_unknown_when_conda_unavailable(self):
        for label, failure, expected in self.CONDA_FAILURES:
            with self.subTest(label), tempfile.TemporaryDirectory() as temp_dir:
                self._write_project(
                    temp_dir, "Alpha", self._environment_config("Alpha", "alpha-env")
                )
                self._write_project(
                    temp_dir, "Beta", self._environment_config("Beta", "beta-env")
                )
                self._write_project(temp_dir, "Bare")
                with (
                    unittest.mock.patch.object(
                        manager,
                        "workspace_path",
                        return_value=pathlib.Path(temp_dir),
                    ),
                    unittest.mock.patch.object(
                        manager, "_registered_projects_from_config", return_value=[]
                    ),
                    unittest.mock.patch.object(
                        manager.subprocess, "run", side_effect=failure
                    ),
                    contextlib.redirect_stdout(io.StringIO()) as stdout,
                ):
                    manager.list_projects(show_details=True)
                output = stdout.getvalue()
                self.assertIn(
                    "Conda Env: alpha-env (unknown: conda unavailable)", output
                )
                self.assertIn(
                    "Conda Env: beta-env (unknown: conda unavailable)", output
                )
                self.assertIn("Conda Env: none configured", output)
                self.assertNotIn("(missing)", output)
                self.assertNotIn("(exists)", output)
                # One warning, however many projects name an environment.
                self.assertEqual(
                    output.count("Warning: Could not fetch Conda environments: "),
                    1,
                )
                self.assertIn(expected, output)

    def test_refresh_project_create_env_stops_when_conda_unavailable(self):
        for label, failure, expected in self.CONDA_FAILURES:
            if label == "timeout":
                # The create path waits longer than the listing does.
                failure = subprocess.TimeoutExpired(
                    ["conda", "env", "list"],
                    manager.CONDA_ENV_LIST_CREATE_TIMEOUT_SECONDS,
                )
                expected = "`conda env list` timed out after 30 seconds"
            for env_file in (None, "environment.yml"):
                self._check_refresh_create_env_stops(label, failure, expected, env_file)

    def _check_refresh_create_env_stops(self, label, failure, expected, env_file):
        with (
            self.subTest(label, env_file=env_file),
            tempfile.TemporaryDirectory() as temp_dir,
        ):
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(
                    manager.subprocess, "run", side_effect=failure
                ) as run_mock,
                contextlib.redirect_stdout(io.StringIO()) as stdout,
                contextlib.redirect_stderr(io.StringIO()) as stderr,
                self.assertRaises(SystemExit) as raised,
            ):
                manager.refresh_project("Alpha", create_env=True, env_file=env_file)
            self.assertEqual(raised.exception.code, 1)
            self.assertEqual(
                run_mock.call_args.kwargs["timeout"],
                manager.CONDA_ENV_LIST_CREATE_TIMEOUT_SECONDS,
            )
            # Only the listing was attempted; nothing tried to create.
            self.assertEqual(
                [call.args[0] for call in run_mock.call_args_list],
                [["conda", "env", "list"]],
            )
            self.assertIn(
                "Could not check for Conda environment 'Alpha'",
                stderr.getvalue(),
            )
            self.assertIn(expected, stderr.getvalue())
            self.assertIn("No environment was created", stderr.getvalue())
            self.assertNotIn("is fully set up", stdout.getvalue())

    def test_refresh_project_create_env_skips_existing_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(
                    manager, "get_conda_environments", return_value={"Alpha"}
                ),
                unittest.mock.patch.object(manager.subprocess, "run") as run_mock,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                manager.refresh_project("Alpha", create_env=True)
        run_mock.assert_not_called()

    def test_get_conda_environments_runs_conda_env_list_with_timeout(self):
        with unittest.mock.patch.object(
            manager.subprocess,
            "run",
            return_value=unittest.mock.Mock(stdout=""),
        ) as run_mock:
            manager.get_conda_environments()
        run_mock.assert_called_once_with(
            ["conda", "env", "list"],
            capture_output=True,
            text=True,
            check=True,
            timeout=manager.CONDA_ENV_LIST_TIMEOUT_SECONDS,
        )

    def test_project_status_classification_for_workspace_entries(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = pathlib.Path(temp_dir)
            initialized = workspace / "Initialized"
            workspace_only = workspace / "WorkspaceOnly"
            legacy_admin = workspace / "LegacyAdmin"
            metadata_only = workspace / "MetadataOnly"
            missing_workdir = workspace / "MissingWorkdir"
            initialized_repo = initialized / "repo"
            initialized_config = initialized / ".taurworks" / "config.toml"
            missing_workdir_config = missing_workdir / ".taurworks" / "config.toml"
            legacy_setup = legacy_admin / "Admin" / "project-setup.source"

            initialized_config.parent.mkdir(parents=True)
            initialized_repo.mkdir(parents=True)
            initialized_config.write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "Initialized"\n\n'
                    '[paths]\nworking_dir = "repo"\n'
                ),
                encoding="utf-8",
            )
            workspace_only.mkdir()
            metadata_only.joinpath(".taurworks").mkdir(parents=True)
            missing_workdir_config.parent.mkdir(parents=True)
            missing_workdir_config.write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "MissingWorkdir"\n\n'
                    '[paths]\nworking_dir = "missing"\n'
                ),
                encoding="utf-8",
            )
            legacy_setup.parent.mkdir(parents=True)
            legacy_setup.write_text("echo should-not-run\n", encoding="utf-8")

            initialized_status = manager.classify_project_entry(initialized)
            workspace_only_status = manager.classify_project_entry(workspace_only)
            legacy_admin_status = manager.classify_project_entry(legacy_admin)
            metadata_only_status = manager.classify_project_entry(metadata_only)
            missing_workdir_status = manager.classify_project_entry(missing_workdir)

        self.assertEqual(
            initialized_status["status"], manager.PROJECT_STATUS_INITIALIZED
        )
        self.assertTrue(initialized_status["activation_eligible"])
        self.assertEqual(initialized_status["working_dir"], "repo")
        self.assertTrue(initialized_status["working_dir_exists"])
        self.assertEqual(
            workspace_only_status["status"], manager.PROJECT_STATUS_WORKSPACE_ONLY
        )
        self.assertFalse(workspace_only_status["activation_eligible"])
        self.assertEqual(
            legacy_admin_status["status"], manager.PROJECT_STATUS_LEGACY_ADMIN
        )
        self.assertFalse(legacy_admin_status["activation_eligible"])
        self.assertIn("not sourced", legacy_admin_status["status_message"])
        self.assertEqual(
            metadata_only_status["status"], manager.PROJECT_STATUS_WORKSPACE_ONLY
        )
        self.assertTrue(metadata_only_status["metadata_dir_exists"])
        self.assertIn("config.toml is missing", metadata_only_status["status_message"])
        self.assertEqual(
            missing_workdir_status["status"], manager.PROJECT_STATUS_INITIALIZED
        )
        self.assertTrue(missing_workdir_status["working_dir_configured"])
        self.assertFalse(missing_workdir_status["working_dir_exists"])
        self.assertFalse(missing_workdir_status["activation_eligible"])
        self.assertIn("missing on disk", missing_workdir_status["status_message"])

    def test_refresh_project_default_does_not_create_conda_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(manager.subprocess, "run") as run_mock,
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                manager.refresh_project("Alpha")

            run_mock.assert_not_called()
            self.assertTrue((pathlib.Path(temp_dir) / "Alpha" / ".taurworks").exists())
        # WI-TAURWORKS-DEBUG-FLAG-0001: narration is suppressed by default;
        # the final result line stays unconditional either way.
        self.assertNotIn("Skipping Conda environment creation", stdout.getvalue())
        self.assertIn("To activate, run: tw activate Alpha", stdout.getvalue())

    def test_refresh_project_debug_shows_narration(self):
        # WI-TAURWORKS-DEBUG-FLAG-0001: debug=True restores the narration
        # that is suppressed by default.
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(manager.subprocess, "run") as run_mock,
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                manager.refresh_project("Alpha", debug=True)

            run_mock.assert_not_called()

        output = stdout.getvalue()
        self.assertIn("Skipping Conda environment creation", output)
        self.assertIn("Creating project directory", output)
        self.assertIn("Creating .taurworks directory", output)
        self.assertIn("Creating repository directory", output)
        self.assertIn("To activate, run: tw activate Alpha", output)

    def test_refresh_project_create_env_creates_conda_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(
                    manager, "get_conda_environments", return_value=set()
                ),
                unittest.mock.patch.object(manager.subprocess, "run") as run_mock,
            ):
                manager.refresh_project("Alpha", create_env=True)

        run_mock.assert_called_once_with(
            ["conda", "create", "--name", "Alpha", "python=3.11", "-y"],
            check=True,
        )

    def test_create_project_default_does_not_create_conda_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(manager.subprocess, "run") as run_mock,
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                manager.create_project("Beta")

            run_mock.assert_not_called()
            self.assertTrue((pathlib.Path(temp_dir) / "Beta" / ".taurworks").exists())
        # WI-TAURWORKS-DEBUG-FLAG-0001: narration is suppressed by default;
        # the final result line stays unconditional either way.
        self.assertNotIn("Skipping Conda environment creation", stdout.getvalue())
        self.assertIn("To activate, run: tw activate Beta", stdout.getvalue())

    def test_create_project_debug_shows_narration(self):
        # WI-TAURWORKS-DEBUG-FLAG-0001: debug=True restores the narration
        # that is suppressed by default.
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(manager.subprocess, "run") as run_mock,
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                manager.create_project("Beta", debug=True)

            run_mock.assert_not_called()

        output = stdout.getvalue()
        self.assertIn("Skipping Conda environment creation", output)
        self.assertIn("To activate, run: tw activate Beta", output)

    def test_create_project_create_env_creates_conda_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(
                    manager, "get_conda_environments", return_value={"Other"}
                ) as list_mock,
                unittest.mock.patch.object(manager.subprocess, "run") as run_mock,
            ):
                manager.create_project("Beta", create_env=True)

        list_mock.assert_called_once_with(
            timeout=manager.CONDA_ENV_LIST_CREATE_TIMEOUT_SECONDS
        )
        run_mock.assert_called_once_with(
            ["conda", "create", "--name", "Beta", "python=3.11", "-y"],
            check=True,
        )

    def test_create_project_create_env_skips_existing_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(
                    manager, "get_conda_environments", return_value={"Beta"}
                ),
                unittest.mock.patch.object(manager.subprocess, "run") as run_mock,
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                manager.create_project("Beta", create_env=True)
            run_mock.assert_not_called()
            # The project itself is still set up around the existing environment.
            self.assertIn("created successfully.", stdout.getvalue())
            self.assertTrue(
                (
                    pathlib.Path(temp_dir) / "Beta" / ".taurworks" / "config.toml"
                ).is_file()
            )

    def test_failed_conda_create_retry_command_keeps_environment_options(self):
        cases = (
            ({}, "`taurworks refresh Beta --create-env`."),
            (
                {"python_version": "3.12", "packages": "numpy,my pkg"},
                "`taurworks refresh Beta --create-env --python 3.12 "
                "--packages 'numpy,my pkg'`.",
            ),
            (
                {"env_file": "envs/my env.yml"},
                "`taurworks refresh Beta --create-env --file 'envs/my env.yml'`.",
            ),
        )
        for function in (manager.create_project, manager.refresh_project):
            for options, expected in cases:
                with (
                    self.subTest(function.__name__, options=options),
                    tempfile.TemporaryDirectory() as temp_dir,
                    unittest.mock.patch.object(
                        manager, "TAURWORKS_WORKSPACE", temp_dir
                    ),
                    unittest.mock.patch.object(
                        manager, "get_conda_environments", return_value=set()
                    ),
                    unittest.mock.patch.object(
                        manager.subprocess,
                        "run",
                        side_effect=subprocess.CalledProcessError(1, ["conda"]),
                    ),
                    contextlib.redirect_stderr(io.StringIO()) as stderr,
                    self.assertRaises(SystemExit),
                ):
                    function("Beta", create_env=True, **options)
                self.assertIn(f"then run {expected}\n", stderr.getvalue())

    def test_create_project_create_env_stops_when_conda_cannot_be_listed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(
                    manager.subprocess,
                    "run",
                    side_effect=FileNotFoundError(
                        2, "No such file or directory", "conda"
                    ),
                ) as run_mock,
                contextlib.redirect_stdout(io.StringIO()) as stdout,
                contextlib.redirect_stderr(io.StringIO()) as stderr,
                self.assertRaises(SystemExit) as raised,
            ):
                manager.create_project("Beta", create_env=True)
            self.assertEqual(raised.exception.code, 1)
            self.assertEqual(
                [call.args[0] for call in run_mock.call_args_list],
                [["conda", "env", "list"]],
            )
            self.assertIn(
                "Could not check for Conda environment 'Beta'", stderr.getvalue()
            )
            self.assertIn("No environment was created", stderr.getvalue())
            self.assertNotIn("created successfully", stdout.getvalue())

    def test_failed_conda_create_is_reported_without_a_traceback(self):
        cases = (
            (None, ["conda", "create", "--name", "My Proj", "python=3.11", "-y"]),
            (
                "environment.yml",
                [
                    "conda",
                    "env",
                    "create",
                    "--name",
                    "My Proj",
                    "--file",
                    "environment.yml",
                ],
            ),
        )
        for function in (manager.create_project, manager.refresh_project):
            for env_file, command in cases:
                with (
                    self.subTest(function.__name__, env_file=env_file),
                    tempfile.TemporaryDirectory() as temp_dir,
                ):
                    failure = subprocess.CalledProcessError(1, command)
                    with (
                        unittest.mock.patch.object(
                            manager, "TAURWORKS_WORKSPACE", temp_dir
                        ),
                        unittest.mock.patch.object(
                            manager, "get_conda_environments", return_value=set()
                        ),
                        unittest.mock.patch.object(
                            manager.subprocess, "run", side_effect=failure
                        ) as run_mock,
                        contextlib.redirect_stdout(io.StringIO()) as stdout,
                        contextlib.redirect_stderr(io.StringIO()) as stderr,
                        self.assertRaises(SystemExit) as raised,
                    ):
                        function("My Proj", create_env=True, env_file=env_file)
                    self.assertEqual(raised.exception.code, 1)
                    run_mock.assert_called_once_with(command, check=True)
                    error = stderr.getvalue()
                    self.assertIn(
                        "Could not create Conda environment 'My Proj': "
                        f"`{shlex.join(command)}` exited with status 1.",
                        error,
                    )
                    retry = "taurworks refresh 'My Proj' --create-env"
                    if env_file:
                        retry += f" --file {env_file}"
                    self.assertIn(f"run `{retry}`.", error)
                    self.assertEqual(stdout.getvalue(), "")
                    # Directories made before the Conda step stay; no config
                    # claims an environment that was never created.
                    project_dir = pathlib.Path(temp_dir) / "My Proj"
                    self.assertTrue((project_dir / ".taurworks").is_dir())
                    self.assertFalse(
                        (project_dir / ".taurworks" / "config.toml").exists()
                    )

    def test_refresh_project_writes_config_toml_not_setup_script(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(manager.subprocess, "run"),
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                manager.refresh_project("Alpha")

            project_dir = pathlib.Path(temp_dir) / "Alpha"
            self.assertFalse(
                (project_dir / ".taurworks" / "project-setup.source").exists()
            )
            self.assertTrue((project_dir / ".taurworks" / "config.toml").is_file())
            config = project_internals.read_project_config(project_dir)
            self.assertEqual("Alpha", config["activation"]["environment"]["name"])
            self.assertEqual("conda", config["activation"]["environment"]["type"])
            self.assertEqual("alpha", config["paths"]["working_dir"])
            self.assertIn(
                "metadata is set up, but no Conda environment was created",
                stdout.getvalue(),
            )

    def test_refresh_project_with_create_env_reports_fully_set_up(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(
                    manager, "get_conda_environments", return_value=set()
                ),
                unittest.mock.patch.object(manager.subprocess, "run"),
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                manager.refresh_project("Alpha", create_env=True)

            self.assertIn("is fully set up.", stdout.getvalue())
            self.assertNotIn(
                "metadata is set up, but no Conda environment", stdout.getvalue()
            )

    def test_refresh_project_does_not_overwrite_existing_environment(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = pathlib.Path(temp_dir) / "Alpha"
            metadata_dir = project_dir / ".taurworks"
            metadata_dir.mkdir(parents=True)
            (metadata_dir / "config.toml").write_text(
                (
                    "schema_version = 1\n\n"
                    '[project]\nname = "Alpha"\n\n'
                    "[activation.environment]\n"
                    'type = "conda"\n'
                    'name = "CustomEnv"\n'
                ),
                encoding="utf-8",
            )

            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(manager.subprocess, "run"),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                manager.refresh_project("Alpha")

            config = project_internals.read_project_config(project_dir)
            self.assertEqual("CustomEnv", config["activation"]["environment"]["name"])

    def test_refresh_project_does_not_crash_on_invalid_existing_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = pathlib.Path(temp_dir) / "Alpha"
            metadata_dir = project_dir / ".taurworks"
            metadata_dir.mkdir(parents=True)
            invalid_config = metadata_dir / "config.toml"
            invalid_config.write_text("this is not [ valid toml\n", encoding="utf-8")

            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(manager.subprocess, "run"),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                manager.refresh_project("Alpha")  # must not raise

            self.assertEqual(
                "this is not [ valid toml\n",
                invalid_config.read_text(encoding="utf-8"),
            )

    def test_create_project_writes_config_toml_not_setup_script(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(manager.subprocess, "run"),
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                manager.create_project("Beta")

            project_dir = pathlib.Path(temp_dir) / "Beta"
            self.assertFalse(
                (project_dir / ".taurworks" / "project-setup.source").exists()
            )
            self.assertTrue((project_dir / ".taurworks" / "config.toml").is_file())
            config = project_internals.read_project_config(project_dir)
            self.assertEqual("Beta", config["activation"]["environment"]["name"])
            self.assertEqual("Beta", config["paths"]["working_dir"])
            self.assertIn(
                "metadata created, but no Conda environment was created",
                stdout.getvalue(),
            )

    def test_create_project_with_create_env_reports_created_successfully(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", temp_dir),
                unittest.mock.patch.object(manager.subprocess, "run"),
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                manager.create_project("Beta", create_env=True)

            self.assertIn("created successfully.", stdout.getvalue())
            self.assertNotIn("metadata created, but no Conda", stdout.getvalue())

    def test_classification_does_not_mutate_files_or_source_legacy_admin(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = pathlib.Path(temp_dir) / "LegacyAdmin"
            setup_script = project_dir / "Admin" / "project-setup.source"
            sentinel = project_dir / "sourced.txt"
            setup_script.parent.mkdir(parents=True)
            setup_script.write_text(
                f"#!/bin/sh\nprintf touched > {sentinel}\n", encoding="utf-8"
            )
            before_paths = sorted(
                path.relative_to(project_dir) for path in project_dir.rglob("*")
            )

            status = manager.classify_project_entry(project_dir)

            after_paths = sorted(
                path.relative_to(project_dir) for path in project_dir.rglob("*")
            )

        self.assertEqual(status["status"], manager.PROJECT_STATUS_LEGACY_ADMIN)
        self.assertEqual(before_paths, after_paths)
        self.assertFalse(sentinel.exists())


def _write_project(
    project_root: pathlib.Path, name: str, working_dir: str | None
) -> None:
    (project_root / ".taurworks").mkdir(parents=True)
    text = f'schema_version = 1\n\n[project]\nname = "{name}"\n'
    if working_dir is not None:
        text += f'\n[paths]\nworking_dir = "{working_dir}"\n'
    (project_root / ".taurworks" / "config.toml").write_text(text, encoding="utf-8")


class ReverseDiscoveryTest(unittest.TestCase):
    """`find_project_root_for_path`: physical walk, then working_dir lookup."""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._temp.name).resolve()
        self.workspace = self.root / "Workspace"
        self.workspace.mkdir()
        self.tempspace = self.root / "Tempspace"
        self.tempspace.mkdir()
        self.xdg = self.root / "xdg"
        (self.xdg / "taurworks").mkdir(parents=True)
        self.write_global_config({})
        env = {
            "HOME": str(self.root),
            "XDG_CONFIG_HOME": str(self.xdg),
            "TAURWORKS_WORKSPACE": str(self.workspace),
        }
        patcher = unittest.mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._temp.cleanup)

    def write_global_config(self, registered: dict[str, pathlib.Path]) -> None:
        text = "schema_version = 1\n"
        for name, root in registered.items():
            text += f'\n[projects.{name}]\nroot = "{root}"\n'
        (self.xdg / "taurworks" / "config.toml").write_text(text, encoding="utf-8")

    def make_linked_project(
        self,
        project_root: pathlib.Path,
        target: pathlib.Path,
        link_name: str = "working_dir",
    ) -> None:
        _write_project(project_root, project_root.name, link_name)
        target.mkdir(parents=True, exist_ok=True)
        (project_root / link_name).symlink_to(target, target_is_directory=True)

    def test_reverse_lookup_finds_workspace_project_from_target_and_subdir(self):
        target = self.tempspace / "Proj" / "working_dir"
        self.make_linked_project(self.workspace / "Proj", target)
        (target / "sub").mkdir()
        for start in (target, target / "sub"):
            with self.subTest(start=start):
                discovery = manager.find_project_root_for_path(start)
                self.assertEqual(self.workspace / "Proj", discovery.root)
                self.assertEqual(
                    project_internals.DiscoverySource.WORKING_DIR_REVERSE_LOOKUP,
                    discovery.source,
                )
                self.assertEqual("Proj", discovery.matched_project)

    def test_physical_walk_wins_over_reverse_lookup(self):
        target = self.tempspace / "Proj" / "working_dir"
        self.make_linked_project(self.workspace / "Proj", target)
        _write_project(self.tempspace / "Proj", "Shadow", None)
        discovery = manager.find_project_root_for_path(target)
        self.assertEqual(self.tempspace / "Proj", discovery.root)
        self.assertEqual(
            project_internals.DiscoverySource.PHYSICAL_WALK, discovery.source
        )

    def test_deepest_resolved_working_dir_wins(self):
        outer = self.tempspace / "Shared"
        inner = outer / "inner"
        self.make_linked_project(self.workspace / "Outer", outer)
        self.make_linked_project(self.workspace / "Inner", inner)
        (inner / "x").mkdir()
        self.assertEqual(
            self.workspace / "Inner",
            manager.find_project_root_for_path(inner / "x").root,
        )
        self.assertEqual(
            self.workspace / "Outer", manager.find_project_root_for_path(outer).root
        )

    def test_shared_target_is_ambiguous_and_never_guessed(self):
        target = self.tempspace / "Shared"
        self.make_linked_project(self.workspace / "Alpha", target)
        self.make_linked_project(self.workspace / "Beta", target)
        discovery = manager.find_project_root_for_path(target)
        self.assertIsNone(discovery.root)
        self.assertTrue(discovery.ambiguous)
        self.assertEqual(
            {self.workspace / "Alpha", self.workspace / "Beta"},
            set(discovery.candidates),
        )
        row, current = manager.find_current_project(target)
        self.assertIsNone(row)
        self.assertTrue(current.ambiguous)

    def test_invalid_working_dir_projects_are_skipped(self):
        target = self.tempspace / "Proj" / "working_dir"
        self.make_linked_project(self.workspace / "Proj", target)
        broken = self.workspace / "Broken"
        _write_project(broken, "Broken", "working_dir")
        (broken / "working_dir").symlink_to(
            self.root / "gone", target_is_directory=True
        )
        looping = self.workspace / "Looping"
        _write_project(looping, "Looping", "loop")
        (looping / "loop").symlink_to(looping / "loop")
        discovery = manager.find_project_root_for_path(target)
        self.assertEqual(self.workspace / "Proj", discovery.root)

    def test_non_utf8_project_config_is_skipped_not_fatal(self):
        target = self.tempspace / "Proj" / "working_dir"
        self.make_linked_project(self.workspace / "Proj", target)
        bad = self.workspace / "Bad"
        (bad / ".taurworks").mkdir(parents=True)
        (bad / ".taurworks" / "config.toml").write_bytes(b'name = "\xff\xfe"\n')
        discovery = manager.find_project_root_for_path(target)
        self.assertEqual(self.workspace / "Proj", discovery.root)
        row = manager.classify_project_entry(bad)
        self.assertFalse(row["activation_eligible"])
        self.assertIn("activation metadata is invalid", row["status_message"])

    def test_registered_project_found_without_workspace(self):
        elsewhere = self.root / "Elsewhere" / "Reg"
        target = self.tempspace / "Reg" / "working_dir"
        self.make_linked_project(elsewhere, target)
        self.write_global_config({"Reg": elsewhere})
        with unittest.mock.patch.dict(
            os.environ, {"TAURWORKS_WORKSPACE": str(self.root / "no-such-ws")}
        ):
            row, discovery = manager.find_current_project(target)
        self.assertEqual(elsewhere, discovery.root)
        self.assertIsNotNone(row)
        self.assertEqual(str(elsewhere), row["path"])

    def test_unrelated_directory_stays_unresolved(self):
        self.make_linked_project(
            self.workspace / "Proj", self.tempspace / "Proj" / "working_dir"
        )
        unrelated = self.root / "unrelated"
        unrelated.mkdir()
        discovery = manager.find_project_root_for_path(unrelated)
        self.assertIsNone(discovery.root)
        self.assertEqual(project_internals.DiscoverySource.NONE, discovery.source)


class NonUtf8ProjectNameTest(unittest.TestCase):
    def test_create_and_refresh_reject_name_before_creating_anything(self):
        for function in (manager.create_project, manager.refresh_project):
            with (
                self.subTest(function.__name__),
                tempfile.TemporaryDirectory() as temp_dir,
            ):
                workspace = os.path.join(temp_dir, "ws")
                with (
                    unittest.mock.patch.object(
                        manager, "TAURWORKS_WORKSPACE", workspace
                    ),
                    unittest.mock.patch.object(manager.subprocess, "run") as run_mock,
                    contextlib.redirect_stderr(io.StringIO()) as stderr,
                    self.assertRaises(SystemExit) as raised,
                ):
                    function("bad\udcff", create_env=True)
                self.assertEqual(raised.exception.code, 1)
                # The message itself must be printable anywhere.
                stderr.getvalue().encode("utf-8")
                self.assertIn("'bad\\udcff' is not valid UTF-8", stderr.getvalue())
                self.assertIn("Nothing was created", stderr.getvalue())
                self.assertFalse(os.path.exists(workspace))
                run_mock.assert_not_called()

    def test_ordinary_non_ascii_name_is_accepted(self):
        manager._require_encodable_project_name("Projet-é-日本")


class LegacySetupFailureTest(unittest.TestCase):
    def test_failure_part_way_names_what_was_already_created(self):
        for function in (manager.create_project, manager.refresh_project):
            with (
                self.subTest(function.__name__),
                tempfile.TemporaryDirectory() as temp_dir,
            ):
                workspace = os.path.join(temp_dir, "ws")
                project_dir = os.path.join(workspace, "demo")
                admin_dir = os.path.join(project_dir, ".taurworks")
                real_makedirs = os.makedirs

                def makedirs(path, *args, **kwargs):
                    if path == admin_dir:
                        raise PermissionError(13, "Permission denied", path)
                    return real_makedirs(path, *args, **kwargs)

                with (
                    unittest.mock.patch.object(
                        manager, "TAURWORKS_WORKSPACE", workspace
                    ),
                    unittest.mock.patch.object(manager.os, "makedirs", makedirs),
                    contextlib.redirect_stderr(io.StringIO()) as stderr,
                    contextlib.redirect_stdout(io.StringIO()) as stdout,
                    self.assertRaises(SystemExit) as raised,
                ):
                    function("demo")
                self.assertEqual(raised.exception.code, 1)
                self.assertEqual(stdout.getvalue(), "")
                self.assertEqual(
                    stderr.getvalue(),
                    f"❌ Error: Could not set up the project at {project_dir}: "
                    f"Permission denied: {admin_dir}. Created before the failure "
                    f"and left in place: directory: {workspace}; "
                    f"directory: {project_dir}\n",
                )
                # Nothing is removed.
                self.assertTrue(os.path.isdir(project_dir))

    def test_missing_conda_executable_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = os.path.join(temp_dir, "ws")
            with (
                unittest.mock.patch.object(manager, "TAURWORKS_WORKSPACE", workspace),
                unittest.mock.patch.object(
                    manager.subprocess,
                    "run",
                    side_effect=FileNotFoundError(
                        2, "No such file or directory", "conda"
                    ),
                ),
                contextlib.redirect_stderr(io.StringIO()) as stderr,
                self.assertRaises(SystemExit) as raised,
            ):
                manager.create_project("demo", create_env=True)
            self.assertEqual(raised.exception.code, 1)
            # Conda is checked before anything is created with it, so a missing
            # executable is reported as Conda being unavailable.
            self.assertIn(
                "Could not check for Conda environment 'demo'", stderr.getvalue()
            )
            self.assertNotIn("Traceback", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
