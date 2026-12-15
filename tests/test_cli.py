"""Command-line interface and workflow selection."""

from __future__ import annotations

import configparser
import re
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from odoo_devops_tools import odoo_compose as odt
from tests.common import WorkspaceTest, cli, fails, ok, project


class CLIContract(WorkspaceTest):

    def test_workflow_is_mandatory(self):
        for command in ("init", "setup", "up", "down", "start", "stop", "status", "inspect", "run", "update", "backup-db", "set-system-parameters", "psql"):
            with self.subTest(command=command):
                error = fails(cli(command), "Missing workflow")
                if command in ("up", "down"):
                    self.assertNotIn(f"odoo-compose venv {command}", error)
        self.assertIn("Workflows", ok(cli("--help")))
        self.assertRegex(ok(cli("--version")), r"odoo-compose [0-9]+\.[0-9]+\.[0-9]+")
        self.assertIn("Workflows", ok(cli()))
        fails(cli("docker", "completion", "bash"))

    def test_workflow_specific_help_and_standalone(self):
        for workflow, present, absent in (
            ("docker", ("--pull", "--create-docker-deploy"),
             ("--reuse-wheelhouse", "--build-bundle", "--restore-bundle", "--clear-pip-cache")),
            ("venv", ("--reuse-wheelhouse", "--build-bundle", "--restore-bundle", "--clear-pip-cache"),
             ("--pull", "--create-docker-deploy")),
        ):
            help_text = ok(cli(workflow, "setup", "--help"))
            for option in ("--build", *present):
                self.assertIn(option, help_text)
            for option in absent:
                self.assertNotIn(option, help_text)
            self.assertIn("Commands:", ok(cli(workflow, "--help")))
            self.assertIn(workflow, ok(cli(workflow, "--version")))
        self.assertIn("--all", ok(cli("venv", "update", "--help")))
        native_help = ok(cli("venv", "--help"))
        for action in ("up", "down"):
            self.assertNotRegex(native_help, rf"(?m)^  {action}\s")
            fails(cli("venv", action, "--help"), "unrecognized arguments")
        for workflow in ("docker", "venv"):
            for action, description in (
                ("start", "in the background"),
                ("stop", "preserving the runtime environment and data"),
                ("run", "in the foreground"),
                ("status", "Show the current runtime state"),
            ):
                with self.subTest(workflow=workflow, action=action):
                    summary = " ".join(ok(cli(workflow, "--help")).split())
                    help_text = " ".join(ok(cli(workflow, action, "--help")).split())
                    self.assertIn(description, summary)
                    self.assertIn(description, help_text)
                    if action != "run":
                        self.assertIn("SERVICE", help_text)
        self.assertIn("in the background", " ".join(ok(cli("docker", "up", "--help")).split()))

    def test_workspace_argument_help_is_consistent(self):
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
        for workflow in ("docker", "venv"):
            for action in ("setup", *odt._LIFECYCLE_COMMANDS[workflow], "inspect", "run", "shell", "psql", "update", "test", "neutralize", "set-system-parameters",
                           "backup-db", "restore-db", "backup-filestore", "restore-filestore", "restic",
                           "backup-filestore-restic", "restore-filestore-restic"):
                with self.subTest(workflow=workflow, action=action):
                    help_text = ok(cli(workflow, action, "--help"))
                    self.assertRegex(help_text, r"-r(?: ROOT)?, --root ROOT")
                    self.assertIn("[workspace] root", " ".join(help_text.split()))
                    section = readme.split(f"### `{action}`\n", 1)[1].split("\n### ", 1)[0]
                    self.assertIn("<code>--root</code>", section)
                    if action in odt._LIFECYCLE_COMMANDS[workflow]:
                        self.assertIn("SERVICE", help_text)
                        self.assertNotIn("ROOT|INI", help_text)
                        self.assertNotIn("ROOT|INI", section)
                        self.assertIn("<dt><code>SERVICE</code></dt>", section)
                    elif action in ("setup", "run", "shell", "psql", "update", "test", "neutralize", "set-system-parameters"):
                        self.assertIn("[ROOT|INI]", help_text)
                        self.assertIn("<dt><code>ROOT|INI</code></dt>", section)
                    else:
                        self.assertNotIn("ROOT|INI", help_text)

    def test_set_system_parameters_without_configured_parameters(self):
        self.project()
        for workflow in ("docker", "venv"):
            with self.subTest(workflow=workflow):
                output = ok(cli(workflow, "set-system-parameters", "-r", self.ws))
                self.assertIn("No system parameters configured", output)

    def test_workspace_root_and_explicit_ini(self):
        base = self.project(where=self.root)
        path = self.root / "new"
        ok(cli("venv", "setup", base, "-r", path, "--no-provisioning-log"))
        self.assertTrue((path / "odoo-project.ini").exists())
        ok(cli("venv", "setup", path, "--no-provisioning-log"))
        ok(cli("venv", "setup", path, "-r", path, "--no-provisioning-log"))
        fails(cli("venv", "setup", path, "-r", self.ws), "must refer to the same directory")
        ok(cli("venv", "setup", "-r", path, "--no-provisioning-log"))
        fails(cli("venv", "setup", base, "--sync", "unknown", "--root", path))
        fails(cli("venv", "setup", "--sync", "--restore-bundle", "missing.zip", "--root", path))

    def test_invalid_setup_options(self):
        for workflow, flags, error in (
            ("venv", ["--create-docker-deploy"], "unrecognized arguments"),
            ("docker", ["--reuse-wheelhouse"], "unrecognized arguments"),
            ("venv", ["--pull"], "unrecognized arguments"),
            ("venv", ["--reuse-wheelhouse"], "requires --build or --build-bundle"),
            ("venv", ["--clear-pip-cache"], "requires a wheelhouse rebuild"),
            ("venv", ["--build", "--reuse-wheelhouse", "--clear-pip-cache"], "requires a wheelhouse rebuild"),
            ("venv", ["--allow-dirty-bundle"], "requires --build-bundle"),
            ("venv", ["--restore-bundle", "x.zip", "--build"], "cannot be combined with"),
            ("venv", ["--restore-bundle", "x.zip", "--build-bundle"], "cannot be combined with"),
            ("docker", ["--build", "--show-last-run"], "cannot be combined with"),
            ("docker", ["--pull", "--show-last-run"], "cannot be combined with"),
            ("venv", ["--sync-force", "unknown"], "invalid choice"),
            ("venv", ["--restore-bundle", "x.zip", "--sync-force", "all"], "cannot be combined with"),
            ("docker", ["--sync-force", "--show-last-run"], "cannot be combined with"),
        ):
            with self.subTest(workflow=workflow, flags=flags):
                fails(cli(workflow, "setup", "--root", self.ws, *flags), error)
                self.assertEqual(list(self.ws.iterdir()), [])

    def test_init_creates_project_template_for_both_workflows(self):
        expected = {
            ".gitignore", "README.md", "addons/.gitkeep", "third-party/.gitkeep",
            "odoo-project.ini", "neutralize/.gitkeep",
        }
        for workflow in ("venv", "docker"):
            with self.subTest(workflow=workflow):
                project = self.root / f"project {workflow}"
                ok(cli(workflow, "init", project, "--set", "odoo:version=18.0"))
                self.assertEqual(expected, {p.relative_to(project).as_posix()
                                            for p in project.rglob("*") if p.is_file()})
                ini = (project / "odoo-project.ini").read_text(encoding="utf-8")
                self.assertIn("version = 18.0", ini)
                self.assertIn("[workspace]\nroot = workspace", ini)
                self.assertIn("path = ${project}/addons", ini)
                self.assertIn("# ${workspace} - selected workspace root", ini)
                self.assertIn("# ${project}", ini)
                self.assertIn("# ${cwd}", ini)
                self.assertEqual("db_host = 127.0.0.1" in ini, workflow == "venv")
                readme = (project / "README.md").read_text(encoding="utf-8")
                self.assertTrue(readme.startswith("# Odoo Project\n"))
                self.assertIn("18.0", readme)
                self.assertIn(f"odoo-compose {workflow} test --test-tags /my_module", readme)
                start = "start" if workflow == "venv" else "up"
                self.assertIn(f"```bash\nodoo-compose {workflow} setup --sync --build\n"
                              f"odoo-compose {workflow} {start}\n```", readme)
                self.assertIn(f"odoo-compose {workflow} run", readme)
                self.assertIn("foreground execution", readme.lower())
                self.assertIn("background", readme)
                if workflow == "docker":
                    self.assertIn("without publishing service ports or starting dependencies", readme)
                    self.assertNotIn("odoo-compose docker up --build", readme)
                else:
                    self.assertIn("configured HTTP port is available on the host", readme)
                self.assertIn(f"odoo-compose {workflow} start", readme)
                self.assertIn(f"odoo-compose {workflow} stop", readme)
                if workflow == "venv":
                    for action in ("up", "down", "status"):
                        self.assertNotRegex(readme, rf"odoo-compose venv {action}\b")
                self.assertFalse((project / ".git").exists())
                # The generated base INI and external addon path are usable by setup.
                workspace = project / "workspace"
                base = project / "odoo-project.ini"
                original = base.read_bytes()
                self.assertIn(f"odoo-compose {workflow} setup --sync --build", readme)
                self.assertIn(f"odoo-compose {workflow} setup -i odoo-project.override.ini", readme)
                self.assertIn(f"odoo-compose {workflow} setup odoo-project.ini", readme)
                self.assertIn("disables automatic loading", readme)
                gitignore = (project / ".gitignore").read_text(encoding="utf-8")
                self.assertIn("/odoo-project.override.ini\n/workspace/", gitignore)
                self.assertNotIn("!/workspace/odoo-project.ini", gitignore)
                self.assertFalse((project / "odoo-project.override.ini").exists())
                self.assertFalse(workspace.exists())
                self.assertIn("paths = ${project}/neutralize", ini)
                self.assertFalse((workspace / "odoo-project.ini").exists())
                ok(cli(workflow, "setup", "--no-provisioning-log", cwd=project))
                self.assertTrue((workspace / "odoo-project.ini").is_file())
                self.assertNotIn("[workspace]", (workspace / "odoo-project.ini").read_text(encoding="utf-8"))
                self.assertEqual(original, base.read_bytes())

    def test_init_current_directory_and_defaults(self):
        ok(cli("venv", "init", cwd=self.ws))
        self.assertTrue((self.ws / "README.md").read_text(encoding="utf-8").startswith("# Odoo Project\n"))
        self.assertIn("version = 19.0", (self.ws / "odoo-project.ini").read_text(encoding="utf-8"))

    def test_init_refuses_collisions_before_writing(self):
        project = self.root / "existing"
        (project / "workspace").mkdir(parents=True)
        ini = project / "odoo-project.ini"
        ini.write_text("existing config", encoding="utf-8")
        fails(cli("venv", "init", project), "already exists")
        self.assertEqual(ini.read_text(encoding="utf-8"), "existing config")
        self.assertFalse((project / "README.md").exists())
        self.assertFalse((project / "addons").exists())
        ini.unlink()
        (project / "addons").write_text("not a directory", encoding="utf-8")
        fails(cli("docker", "init", project), "not a real directory")
        self.assertFalse((project / "README.md").exists())
        (project / "addons").unlink()
        (project / "third-party").mkdir()
        gitkeep = project / "third-party/.gitkeep"
        gitkeep.write_text("existing placeholder", encoding="utf-8")
        fails(cli("venv", "init", project), "already exists")
        self.assertEqual("existing placeholder", gitkeep.read_text(encoding="utf-8"))
        self.assertFalse((project / "README.md").exists())
        self.assertFalse((project / "addons").exists())

    def test_init_invalid_options_and_help_have_no_side_effects(self):
        project = self.root / "missing"
        for workflow in ("venv", "docker"):
            fails(cli(workflow, "init", project, "--name", "My ERP"), "unrecognized arguments")
            help_text = ok(cli(workflow, "init", project, "--help"))
            self.assertIn("--set", help_text)
            self.assertIn("--extra-var", help_text)
            self.assertNotIn("--odoo-version", help_text)
            for options, message in (
                (("--odoo-version", "18.0"), "unrecognized arguments"),
                (("--set", "odoo:version=99.0"), "Unsupported Odoo version"),
                (("-S", "malformed"), "Invalid -S/--set"),
                (("-e", "malformed"), "Invalid -e/--extra-var"),
                (("-S", "odoo:unknown=value"), "unsupported option"),
                (("-S", "config:addons_path=unsafe"), "addons_path"),
                (("-S", "docker:restart=invalid"), "Invalid option 'restart'"),
            ):
                with self.subTest(workflow=workflow, options=options):
                    fails(cli(workflow, "init", project, *options), message)
                    self.assertFalse(project.exists())
            self.assertNotIn("--name", help_text)
        self.assertFalse(project.exists())

    def test_init_configuration_overrides(self):
        for workflow in ("venv", "docker"):
            with self.subTest(workflow=workflow):
                project = self.root / workflow
                ok(cli(workflow, "init", project,
                       "-e", "release=17.0", "--extra-var", "release=18.0",
                       "-e", "suffix=local", "-S", "vars:suffix=dev",
                       "-S", "odoo:version=${vars:release}",
                       "--set", "config:db_name=odoo_${vars:suffix}",
                       "-S", "config:http_port=8070", "--set", "config:http_port=8071",
                       "-S", "neutralize:paths=../neutralize/common\n../neutralize/testing"))
                workspace = project / "workspace"
                base = project / "odoo-project.ini"
                original = base.read_bytes()
                cp = configparser.ConfigParser(interpolation=configparser.ExtendedInterpolation())
                cp.read(base, encoding="utf-8")
                self.assertEqual(cp.get("odoo", "version", raw=True), "${vars:release}")
                self.assertEqual(cp.get("odoo", "version"), "18.0")
                self.assertEqual(cp.get("vars", "suffix"), "dev")
                self.assertEqual(cp.get("config", "db_name"), "odoo_dev")
                self.assertEqual(cp.get("config", "http_port"), "8071")
                self.assertEqual(cp.get("neutralize", "paths").splitlines(),
                                 ["../neutralize/common", "../neutralize/testing"])
                self.assertIn(b"# Optional: use your own Git mirror", original)
                self.assertIn("18.0", (project / "README.md").read_text(encoding="utf-8"))
                self.assertFalse((workspace / "odoo-project.ini").exists())
                ok(cli(workflow, "setup", "--no-provisioning-log", cwd=project))
                self.assertEqual(base.read_bytes(), original)
                cp.read(workspace / "odoo-project.ini", encoding="utf-8")
                self.assertEqual(cp.get("config", "db_name"), "odoo_dev")
                cfg = odt.load_project_config(workspace / "odoo-project.ini", log_resolved=False)
                self.assertEqual(cfg.config["db_name"], "odoo_dev")

    def test_init_preserves_unrelated_files(self):
        original = self.ws / "LICENSE"
        original.write_text("existing", encoding="utf-8")
        ok(cli("docker", "init", self.ws))
        self.assertEqual("existing", original.read_text(encoding="utf-8"))
        fails(cli("docker", "init", self.ws), "already exists")

    def test_init_rejects_symlink_destinations(self):
        outside = self.root / "outside"
        outside.mkdir()
        try:
            (self.ws / "addons").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlinks unavailable")
        fails(cli("venv", "init", self.ws), "not a real directory")
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.ws / "README.md").exists())


@pytest.mark.parametrize("workflow", ["docker", "venv"])
def test_project_identity_is_unique_and_stable(tmp_path, workflow):
    identities = []
    for name in ("one", "two"):
        project = tmp_path / name
        ok(cli(workflow, "init", project))
        source = project / "odoo-project.ini"
        original = source.read_bytes()
        root = project / "workspace"

        def identity():
            if workflow == "docker":
                compose = (root / "compose.yaml").read_text(encoding="utf-8")
                return re.search(r'^name: "([a-z0-9][a-z0-9_-]*)"$', compose, re.M)[1]
            return odt.load_project_config(root / "odoo-project.ini", log_resolved=False).config["db_name"]

        ok(cli(workflow, "setup", cwd=project))
        first = identity()
        ok(cli(workflow, "setup", cwd=project))
        assert identity() == first
        assert source.read_bytes() == original
        identities.append(first)
    assert identities[0] != identities[1]


def test_main_does_not_mutate_argv(capsys):
    original = sys.argv[:]
    for workflow in ("docker", "venv"):
        with pytest.raises(SystemExit) as exc:
            odt.main([workflow, "setup", "--help"])
        assert exc.value.code == 0
        assert "setup" in capsys.readouterr().out
        assert sys.argv == original


@pytest.mark.parametrize("workflow", ["docker", "venv"])
@pytest.mark.parametrize("action", ["run", "shell", "update", "test"])
def test_runtime_ini_and_root_select_same_workspace(tmp_path, monkeypatch, workflow, action):
    root = tmp_path / "workspace"
    root.mkdir()
    project(root, "[config]\ndb_name = demo\n")
    monkeypatch.chdir(tmp_path)
    builder_name = "_build_native_odoo_command" if workflow == "venv" else "_build_docker_odoo_command"
    with patch.object(odt, builder_name, return_value=["odoo"]) as builder, \
            patch.object(odt.subprocess, "run") as execute:
        execute.return_value.returncode = 0
        for args in (["workspace"], ["workspace/odoo-project.ini"], ["-r", "workspace"], ["--root", "workspace"], ["workspace", "-r", "workspace"]):
            assert odt._run_odoo_cli(workflow, action, [*args, "-i", "base"], "odoo-compose") == 0
            assert builder.call_args.args[-1] == ["-i", "base"]
            assert execute.call_args.kwargs["cwd"] == root.resolve()
        assert odt._run_odoo_cli(workflow, action, ["-r", "workspace", "--", "-r", "dbuser"], "odoo-compose") == 0
        assert builder.call_args.args[-1] == ["-r", "dbuser"]
        with pytest.raises(SystemExit) as exc:
            odt._run_odoo_cli(workflow, action, ["workspace", "-r", "."], "odoo-compose")
        assert exc.value.code == 2
        (root / "odoo-project.ini").unlink()
        with pytest.raises(SystemExit) as exc:
            odt._run_odoo_cli(workflow, action, ["workspace"], "odoo-compose")
        assert exc.value.code == 2
        assert execute.call_count == 6


@pytest.mark.parametrize("workflow", ["docker", "venv"])
def test_lifecycle_selects_services_not_positional_workspace(tmp_path, monkeypatch, workflow):
    root = tmp_path / "odoo"
    root.mkdir()
    project(root)
    project(tmp_path)
    monkeypatch.chdir(tmp_path)
    with patch.object(odt, f"_run_{'native' if workflow == 'venv' else 'docker'}_lifecycle", return_value=0) as run:
        for action in odt._LIFECYCLE_COMMANDS[workflow]:
            # Even a directory containing a valid project INI is a service name.
            assert odt._run_lifecycle_cli(workflow, action, ["odoo"], "odoo-compose") == 0
            assert run.call_args.args[:3] == (action, tmp_path.resolve(), tmp_path.resolve() / "odoo-project.ini")
            assert run.call_args.args[3].services == ["odoo"]
            assert odt._run_lifecycle_cli(workflow, action, ["--root", str(root)], "odoo-compose") == 0
            assert run.call_args.args[:3] == (action, root.resolve(), root.resolve() / "odoo-project.ini")
            assert run.call_args.args[3].services == []
            assert odt._run_lifecycle_cli(workflow, action, ["odoo", "--root", str(root)], "odoo-compose") == 0
            assert run.call_args.args[3].services == ["odoo"]
        # A workspace cannot be selected by its name from an unconfigured directory.
        (tmp_path / "odoo-project.ini").unlink()
        run.reset_mock()
        with pytest.raises(SystemExit) as exc:
            odt._run_lifecycle_cli(workflow, "start", ["odoo"], "odoo-compose")
        assert exc.value.code == 2
        run.assert_not_called()
        # Routing through the current project INI remains available.
        project(tmp_path, "[workspace]\nroot = odoo\n")
        assert odt._run_lifecycle_cli(workflow, "start", ["odoo"], "odoo-compose") == 0
        assert run.call_args.args[:3] == ("start", root.resolve(), root.resolve() / "odoo-project.ini")
        assert run.call_args.args[3].services == ["odoo"]


@pytest.mark.parametrize("target", ["docker", "venv"])
def test_cli_backup_restore_paths_use_cwd(tmp_path, target, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    project(root, "[config]\ndb_name = demo\n")
    monkeypatch.chdir(tmp_path)
    args = ["-r", str(root)]
    for kind, extension in (("db", ".dump"), ("filestore", ".tar.gz")):
        destination = Path("backups") / ("backup" + extension)
        with patch.object(odt, "_workspace_command", return_value=b""):
            assert odt._run_backup_restore_cli(target, "backup-" + kind, args + [str(destination)], "odoo-compose") == 0
            assert destination.is_file()
            assert not (root / destination).exists()
            assert odt._run_backup_restore_cli(target, "backup-" + kind, args, "odoo-compose") == 0
            assert list((root / "odoo-backups").glob("*" + extension))
        restore = "_restore_database" if kind == "db" else "_restore_filestore"
        # A same-named workspace file must not take precedence.
        (root / destination).parent.mkdir(exist_ok=True)
        (root / destination).touch()
        with patch.object(odt, restore, return_value=0) as execute:
            assert odt._run_backup_restore_cli(target, "restore-" + kind, args + [str(destination)], "odoo-compose") == 0
            assert execute.call_args.args[5] == destination.resolve()
            destination.unlink()
            assert odt._run_backup_restore_cli(target, "restore-" + kind, args + [str(destination)], "odoo-compose") == 1
            execute.assert_called_once()


@pytest.mark.parametrize("target", ["docker", "venv"])
@pytest.mark.parametrize("repository", ["backups/restic", "local:backups/restic", "sftp:user@host:/backups"])
def test_restic_environment_paths_use_cwd(tmp_path, target, repository, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    project(root, "[config]\ndb_name = demo\n")
    monkeypatch.chdir(tmp_path)
    password = tmp_path / "password.txt"
    password.write_text("secret", encoding="utf-8")
    monkeypatch.setenv("RESTIC_REPOSITORY", repository)
    monkeypatch.setenv("RESTIC_PASSWORD_FILE", "password.txt")
    monkeypatch.setenv("RESTIC_BIN", "tools/restic")
    with patch.object(odt, "_workspace_command", return_value=b"") as run:
        assert odt._run_backup_restore_cli(target, "restic", ["-r", str(root), "snapshots"], "odoo-compose") == 0
    command, cwd = run.call_args.args
    env = run.call_args.kwargs["env"]
    expected = repository if repository.startswith("sftp:") else str((tmp_path / "backups/restic").resolve())
    assert cwd == root.resolve()
    assert env["RESTIC_REPOSITORY"] == expected
    assert env["RESTIC_PASSWORD_FILE"] == str(password.resolve())
    assert command[-1] == "snapshots"
    if target == "venv":
        assert command[0] == str((tmp_path / "tools/restic").resolve())
    else:
        assert any(str(password.resolve()) in arg for arg in command)
        if repository.startswith("sftp:"):
            assert f"RESTIC_REPOSITORY={expected}" in command
        else:
            assert any(arg.startswith(expected + ":") for arg in command)
    assert odt.os.environ["RESTIC_REPOSITORY"] == repository
    assert odt.os.environ["RESTIC_PASSWORD_FILE"] == "password.txt"
