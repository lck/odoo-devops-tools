"""Command-line interface and workflow selection."""

from __future__ import annotations

import configparser
import re
import sys
from pathlib import Path

import pytest

from odoo_devops_tools import odoo_compose as odt
from tests.common import WorkspaceTest, cli, fails, ok, run


class CLIContract(WorkspaceTest):

    def test_workflow_is_mandatory(self):
        for command in ("init", "setup", "up", "down", "status", "run", "update", "backup-db", "set-system-parameters"):
            with self.subTest(command=command):
                fails(cli(command), "Missing workflow")
        self.assertIn("Workflows", ok(cli("--help")))
        self.assertRegex(ok(cli("--version")), r"odoo-compose [0-9]+\.[0-9]+\.[0-9]+")
        self.assertIn("Workflows", ok(cli()))
        fails(cli("docker", "completion", "bash"))

    def test_workflow_specific_help_and_standalone(self):
        for workflow, present, absent in (
            ("docker", "--create-docker-deploy", "--create-venv"),
            ("venv", "--create-venv", "--create-docker-deploy"),
        ):
            help_text = ok(cli(workflow, "setup", "--help"))
            self.assertIn(present, help_text)
            self.assertNotIn(absent, help_text)
            self.assertIn("Commands:", ok(cli(workflow, "--help")))
            self.assertIn(workflow, ok(cli(workflow, "--version")))
        self.assertIn("--create-venv", ok(cli("venv", "setup", "--help")))
        self.assertIn("--all", ok(cli("venv", "update", "--help")))
        self.assertIn("--create-venv", ok(run(sys.executable, "-S", str(Path(__file__).resolve().parents[1] / "odoo_devops_tools/odoo_compose.py"), "venv", "setup", "--help")))

    def test_workspace_argument_help_is_consistent(self):
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
        for workflow in ("docker", "venv"):
            for action in ("setup", "up", "down", "status", "run", "shell", "update", "test", "neutralize", "set-system-parameters",
                           "backup-db", "restore-db", "backup-filestore", "restore-filestore", "restic",
                           "backup-filestore-restic", "restore-filestore-restic"):
                with self.subTest(workflow=workflow, action=action):
                    help_text = ok(cli(workflow, action, "--help"))
                    self.assertRegex(help_text, r"-r(?: ROOT)?, --root ROOT")
                    self.assertIn("[workspace] root", " ".join(help_text.split()))
                    section = readme.split(f"### `{action}`\n", 1)[1].split("\n### ", 1)[0]
                    self.assertIn("<code>--root</code>", section)
                    if action in ("setup", "up", "down", "status", "run", "shell", "update", "test", "neutralize", "set-system-parameters"):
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
        fails(cli("venv", "setup", base, "--sync", "--sync-addons", "--root", path))
        fails(cli("venv", "setup", "--sync", "--create-from-bundle", "missing.zip", "--root", path))

    def test_invalid_docker_only_options_for_venv(self):
        fails(cli("venv", "setup", "--root", self.ws, "--create-docker-deploy"))
        fails(cli("docker", "setup", "--root", self.ws, "--create-venv"))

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
                self.assertNotIn("in its README", readme)
                self.assertIn("18.0", readme)
                self.assertIn(f"odoo-compose {workflow} test --test-tags /my_module", readme)
                self.assertIn("odoo-compose venv run" if workflow == "venv" else
                              "odoo-compose docker up --build", readme)
                if workflow == "venv":
                    for action in ("up", "down", "status"):
                        self.assertNotRegex(readme, rf"odoo-compose venv {action}\b")
                self.assertFalse((project / ".git").exists())
                # The generated base INI and external addon path are usable by setup.
                workspace = project / "workspace"
                base = project / "odoo-project.ini"
                original = base.read_bytes()
                self.assertIn(f"odoo-compose {workflow} setup --sync", readme)
                self.assertIn(f"odoo-compose {workflow} setup -i odoo-project-local.ini --sync", readme)
                gitignore = (project / ".gitignore").read_text(encoding="utf-8")
                self.assertIn("/odoo-project-local.ini\n/workspace/", gitignore)
                self.assertNotIn("!/workspace/odoo-project.ini", gitignore)
                self.assertFalse((project / "odoo-project-local.ini").exists())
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
                return re.search(r"^name: ([a-z0-9][a-z0-9_-]*)$", compose, re.M)[1]
            return odt.load_project_config(root / "odoo-project.ini", log_resolved=False).config["db_name"]

        ok(cli(workflow, "setup", cwd=project))
        first = identity()
        ok(cli(workflow, "setup", cwd=project))
        assert identity() == first
        assert source.read_bytes() == original
        identities.append(first)
    assert identities[0] != identities[1]
