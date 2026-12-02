"""Command-line interface and workflow selection."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from tests.common import WorkspaceTest, cli, fails, ok, run


class CLIContract(WorkspaceTest):

    def test_workflow_is_mandatory(self):
        for command in ("init", "setup", "up", "down", "status", "run", "update", "backup-db"):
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

    def test_workspace_root_shorthand_and_duplicate_flags(self):
        path = self.root / "new"
        ok(cli("venv", "setup", path, "--no-provisioning-log"))
        self.assertTrue((path / "odoo-project.ini").exists())
        fails(cli("venv", "setup", path, "--root", path))
        fails(cli("venv", "setup", "--sync", "--sync-addons", "--root", path))
        fails(cli("venv", "setup", "--sync", "--create-from-bundle", "missing.zip", "--root", path))

    def test_invalid_docker_only_options_for_venv(self):
        fails(cli("venv", "setup", "--root", self.ws, "--create-docker-deploy"))
        fails(cli("docker", "setup", "--root", self.ws, "--create-venv"))

    def test_init_creates_project_template_for_both_workflows(self):
        expected = {
            ".gitignore", "README.md", "addons/.gitkeep", "third-party/.gitkeep",
            "workspace/odoo-project-base.ini", "workspace/neutralize/.gitkeep",
        }
        for workflow in ("venv", "docker"):
            with self.subTest(workflow=workflow):
                project = self.root / f"project {workflow}"
                ok(cli(workflow, "init", project, "--odoo-version", "18.0"))
                self.assertEqual(expected, {p.relative_to(project).as_posix()
                                            for p in project.rglob("*") if p.is_file()})
                ini = (project / "workspace/odoo-project-base.ini").read_text(encoding="utf-8")
                self.assertIn("version = 18.0", ini)
                self.assertIn("path = ../addons", ini)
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
                base = workspace / "odoo-project-base.ini"
                original = base.read_bytes()
                self.assertIn(f"odoo-compose {workflow} setup odoo-project-base.ini --sync", readme)
                self.assertIn(f"odoo-compose {workflow} setup odoo-project-base.ini -i odoo-project-local.ini --sync", readme)
                gitignore = (project / ".gitignore").read_text(encoding="utf-8")
                self.assertIn("/workspace/*\n!/workspace/odoo-project-base.ini\n!/workspace/neutralize/", gitignore)
                self.assertNotIn("!/workspace/odoo-project.ini", gitignore)
                self.assertFalse((workspace / "odoo-project-local.ini").exists())
                self.assertFalse((workspace / "odoo-project.ini").exists())
                ok(cli(workflow, "setup", base.name, "--no-provisioning-log", cwd=workspace))
                self.assertTrue((workspace / "odoo-project.ini").is_file())
                self.assertEqual(original, base.read_bytes())

    def test_init_current_directory_and_defaults(self):
        ok(cli("venv", "init", cwd=self.ws))
        self.assertTrue((self.ws / "README.md").read_text(encoding="utf-8").startswith("# Odoo Project\n"))
        self.assertIn("version = 19.0", (self.ws / "workspace/odoo-project-base.ini").read_text(encoding="utf-8"))

    def test_init_refuses_collisions_before_writing(self):
        project = self.root / "existing"
        (project / "workspace").mkdir(parents=True)
        ini = project / "workspace/odoo-project-base.ini"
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
        fails(cli("venv", "init", project, "--odoo-version", "99.0"))
        for workflow in ("venv", "docker"):
            fails(cli(workflow, "init", project, "--name", "My ERP"), "unrecognized arguments")
            help_text = ok(cli(workflow, "init", project, "--help"))
            self.assertIn("--odoo-version", help_text)
            self.assertNotIn("--name", help_text)
        self.assertFalse(project.exists())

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
