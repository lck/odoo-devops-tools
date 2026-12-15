"""INI settings, validation, merging and external templates."""

from __future__ import annotations

import configparser
import json
import os
import unittest
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import threading
from unittest.mock import patch

import pytest

from odoo_devops_tools import odoo_compose as odt
from tests.common import DEFAULT_INI, WorkspaceTest, cli, fails, ok, project, make_nested_addons, write_addon_project
from tests.test_git import git


class IniConfiguration(WorkspaceTest):

    def test_ini_layers_and_overrides(self):
        base = self.root / "base.ini"
        base.write_text("[odoo]\nversion = 19.0\n[vars]\nsuffix = 42\n[config]\ndb_name = test${vars:suffix}\n", encoding="utf-8")
        addons = self.root / "extras.ini"
        addons.write_text("[config]\nlog_level = info\n", encoding="utf-8")
        ok(cli("venv", "setup", base, "-i", addons, "--root", self.ws, "-e", "suffix=99", "--set", "config:log_level=debug", "--no-provisioning-log"))
        ini = (self.ws / "odoo-project.ini").read_text()
        conf = (self.ws / "odoo-configs/odoo-server.conf").read_text()
        self.assertIn("db_name = test99", conf)
        self.assertIn("log_level = debug", conf)
        self.assertIn("suffix = 99", ini)
        self.assertIn("log_level = debug", ini)
        self.assertTrue((self.ws / ".odt-env/last-resolved-project.ini").exists())

    def test_neutralize_paths_layer_and_cli_override(self):
        base = self.root / "base.ini"
        base.write_text(DEFAULT_INI + "[neutralize]\npaths =\n    common\n    development\n", encoding="utf-8")
        extra = self.root / "local.ini"
        extra.write_text("[neutralize]\npaths =\n    common\n    testing\n", encoding="utf-8")
        for workflow in ("docker", "venv"):
            with self.subTest(workflow=workflow):
                ok(cli(workflow, "setup", base, "-i", extra, "--root", self.ws, "--no-provisioning-log"))
                cp = odt._read_ini(self.ws / "odoo-project.ini")
                self.assertEqual(odt._get_ini_list(cp, "neutralize", "paths"), ["common", "testing"])
                self.setup_ws(workflow, "--set", "neutralize:paths=custom")
                cp = odt._read_ini(self.ws / "odoo-project.ini")
                self.assertEqual(odt._get_ini_list(cp, "neutralize", "paths"), ["custom"])
                self.setup_ws(workflow, "--set", "neutralize:paths=")
                cp = odt._read_ini(self.ws / "odoo-project.ini")
                self.assertTrue(cp.has_option("neutralize", "paths"))
                self.assertEqual(odt._get_ini_list(cp, "neutralize", "paths"), [])

    def test_overrides_do_not_duplicate_existing_sections(self):
        self.project("[odoo]\nversion = 19.0\n[config]\ndb_name = a\n")
        self.setup_ws("venv", "--set", "config:db_name=b")
        ini = (self.ws / "odoo-project.ini").read_text()
        self.assertEqual(ini.count("[config]"), 1)
        self.assertIn("db_name = b", ini)

    def test_default_database_name_and_custom_data_dir(self):
        self.project("[odoo]\nversion = 19.0\n[config]\ndata_dir = custom-data\n")
        self.setup_ws()
        conf = (self.ws / "odoo-configs/odoo-server.conf").read_text()
        self.assertIn("data_dir", conf)
        self.assertIn("custom-data", conf)
        self.assertIn("db_name", (self.ws / "odoo-project.ini").read_text())

    def test_unsafe_addon_section_names(self):
        for name in ("..", "../outside", "nested/repo", r"nested\repo", "C:drive", "repo&other"):
            with self.subTest(name=name):
                self.project(DEFAULT_INI + f"[addons.{name}]\nrepo = https://example.invalid/addon.git\n")
                fails(self.invoke("venv", "setup", "--no-provisioning-log"), "Invalid addon section name")

    @unittest.skipIf(os.name == "nt", "Windows symlinks require developer-mode privileges")

    def test_symlink_escape_rejected_for_implicit_addons(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.ws / "odoo-addons").mkdir()
        (self.ws / "odoo-addons/safe").symlink_to(outside, target_is_directory=True)
        self.project(DEFAULT_INI + "[addons.safe]\nrepo = https://example.invalid/repo\nbranch = 19.0\n")
        fails(self.invoke("venv", "setup", "--no-provisioning-log"), "Unsafe addon destination")
        self.assertFalse((outside / ".git").exists())
        self.project(DEFAULT_INI + f"[addons.safe]\npath = {outside}\n")
        self.setup_ws()
        self.assertIn(str(outside), (self.ws / "odoo-configs/odoo-server.conf").read_text())

    def test_reject_invalid_database_names(self):
        for value in ("a; echo BAD", "name/other", "../db"):
            with self.subTest(value=value):
                self.project(DEFAULT_INI + f"[config]\ndb_name = {value}\n")
                fails(self.invoke("docker", "setup", "--no-provisioning-log"))


class IniSourceTests(WorkspaceTest):

    def neutralize(self, workflow, workspace, *args, cwd):
        # Exercise workspace routing and SQL rendering without a real database.
        layout = odt.Layout.from_root(workspace)
        cfg = odt.load_project_config(layout.project_ini, log_resolved=False)
        db_name = odt._docker_default_db_name(cfg) if workflow == "docker" else odt._native_default_db_name(cfg)
        if workflow == "venv":
            for path in (odt._venv_executable(layout.venv_dir), layout.odoo_dir / "odoo-bin"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
        previous = Path.cwd()
        try:
            os.chdir(cwd)
            with patch.object(odt.subprocess, "run") as run, patch.object(odt, "_run_neutralize_command") as execute:
                run.return_value.returncode = 0
                run.return_value.stdout = (db_name + "\n").encode()
                self.assertEqual(odt._run_neutralize_cli(workflow, [str(arg) for arg in args], "odoo-compose"), 0)
                self.assertEqual(run.call_args.kwargs["cwd"], workspace.resolve())
                return [call.kwargs["input_sql"] for call in execute.call_args_list[1:]]
        finally:
            os.chdir(previous)

    def test_declared_workspace_root_and_effective_runtime_configuration(self):
        for workflow in ("docker", "venv"):
            with self.subTest(workflow=workflow):
                project = self.root / workflow
                project.mkdir()
                source = self.project(DEFAULT_INI + "[workspace]\nroot = work\n[vars]\nlabel = base\n"
                                      "[neutralize]\npaths = ../neutralize\n", where=project)
                original = source.read_bytes()
                local = project / "local.ini"
                local.write_text("[workspace]\nroot = wrong\n[vars]\nlabel = local\n", encoding="utf-8")
                scripts = project / "neutralize"
                scripts.mkdir()
                (scripts / "01.sql").write_text("SELECT ${vars:label};", encoding="utf-8")
                workspace = project / "work"
                effective = workspace / "odoo-project.ini"
                fails(cli(workflow, "neutralize", cwd=project), "workspace ROOT does not exist")
                self.assertFalse(workspace.exists())
                output = ok(cli(workflow, "setup", "-i", local.name, cwd=project))
                self.assertIn(f"Workspace ROOT: {workspace.resolve()} (from [workspace] root)", output)
                self.assertEqual(source.read_bytes(), original)
                self.assertFalse((project / "wrong").exists())
                self.assertNotIn("[workspace]", effective.read_text(encoding="utf-8"))
                self.assertIn("label = local", effective.read_text(encoding="utf-8"))
                with effective.open("a", encoding="utf-8") as f:
                    f.write("\n[workspace]\nroot = wrong-again\n")
                for args in ((), (source,), (workspace,), ("-r", workspace)):
                    self.assertEqual(self.neutralize(workflow, workspace, *args, cwd=project),
                                     ["SELECT E'local';"])
                self.assertFalse((workspace / "wrong-again").exists())
                self.assertTrue((workspace / ".odt-env/last-provisioning.json").is_file())
                ok(cli(workflow, "setup", "--show-last-run", cwd=project))
                other = project / "testing"
                ok(cli(workflow, "setup", source, "-r", other, "-i", local, cwd=self.root))
                self.assertTrue((other / "odoo-project.ini").is_file())
                self.assertNotIn("[workspace]", (other / "odoo-project.ini").read_text(encoding="utf-8"))
                self.assertEqual(self.neutralize(workflow, other, source, "-r", other, cwd=self.root),
                                 ["SELECT E'local';"])
                self.assertEqual(source.read_bytes(), original)
                fails(cli(workflow, "neutralize", workspace, "-r", other), "must refer to the same directory")
                ok(cli(workflow, "setup", workspace, cwd=project))
                self.assertIn("label = local", effective.read_text(encoding="utf-8"))
                ok(cli(workflow, "setup", cwd=project))
                self.assertIn("label = base", effective.read_text(encoding="utf-8"))
                self.assertNotIn("[workspace]", effective.read_text(encoding="utf-8"))

    def test_builtin_path_variables_in_setup_and_runtime(self):
        invocation = self.root / "invocation"
        invocation.mkdir()
        for workflow in ("docker", "venv"):
            with self.subTest(workflow=workflow):
                project = self.root / (workflow + " project")
                (project / "addons").mkdir(parents=True)
                scripts = project / "neutralize"
                scripts.mkdir()
                (scripts / "01.sql").write_text("SELECT ${vars:origin};", encoding="utf-8")
                source = self.project(DEFAULT_INI +
                    "[workspace]\nroot = ${cwd}/work\n"
                    "[addons.custom]\npath = ${project}/addons\n"
                    "[vars]\nproject = cannot-shadow-builtin\n"
                    "origin = ${project}\nworking = ${cwd}\n"
                    "literal = \\${project}\n"
                    "[neutralize]\npaths = ${project}/neutralize\n"
                    "[config]\ndb_name = test_db\n", where=project)
                original = source.read_bytes()
                include = self.root / "include.ini"
                include.write_text("[workspace]\nroot = ignored\n[vars]\n"
                                   "actual_root = ${workspace}\n"
                                   "nested = ${vars:origin}\n", encoding="utf-8")
                workspace = self.root / (workflow + " workspace")
                output = ok(cli(workflow, "setup", source, "-i", include, "-r", workspace,
                                "-e", "origin=${project}", "-S", "config:data_dir=${workspace}/data",
                                cwd=invocation))
                for name, value in (("workspace", workspace), ("project", project), ("cwd", invocation)):
                    self.assertIn(f"${{{name}}}: {value.resolve()}", output)
                effective = workspace / "odoo-project.ini"
                cp = odt._read_ini(effective)
                self.assertEqual(cp.get("vars", "origin"), str(project.resolve()))
                self.assertEqual(cp.get("vars", "nested"), str(project.resolve()))
                self.assertEqual(cp.get("vars", "working"), str(invocation.resolve()))
                self.assertEqual(cp.get("vars", "actual_root"), str(workspace.resolve()))
                self.assertEqual(cp.get("vars", "literal"), "${project}")
                self.assertEqual(cp.get("vars", "project"), "cannot-shadow-builtin")
                self.assertEqual(cp.get("vars", "nested", raw=True), "${vars:origin}")
                self.assertEqual(os.path.normpath(cp.get("addons.custom", "path")), str((project / "addons").resolve()))
                self.assertEqual(os.path.normpath(cp.get("config", "data_dir")), str((workspace / "data").resolve()))
                self.assertFalse(cp.has_section("workspace"))
                self.assertEqual(source.read_bytes(), original)
                self.assertEqual(self.neutralize(workflow, workspace, workspace, cwd=self.root),
                                 ["SELECT " + odt._neutralize_sql_literal(str(project.resolve())) + ";"])
                before = effective.read_bytes()
                ok(cli(workflow, "setup", workspace, cwd=self.root))
                self.assertEqual(before, effective.read_bytes())
                # ${cwd} can also select ROOT, without a CLI override.
                ok(cli(workflow, "setup", source, cwd=invocation))
                cp = odt._read_ini(invocation / "work/odoo-project.ini")
                self.assertEqual(cp.get("vars", "origin"), str(project.resolve()))
                self.assertFalse((project / "ignored").exists())

    def test_builtin_project_root_and_circular_workspace_reference(self):
        project = self.root / "project"
        source = self.project(DEFAULT_INI + "[workspace]\nroot = ${project}/work\n"
                              "[vars]\nactual = ${workspace}\n", where=project)
        ok(cli("docker", "setup", source, cwd=self.ws))
        effective = project / "work/odoo-project.ini"
        self.assertEqual(odt._read_ini(effective).get("vars", "actual"), str(effective.parent.resolve()))
        source.write_text(DEFAULT_INI + "[workspace]\nroot = ${workspace}/nested\n", encoding="utf-8")
        fails(cli("docker", "setup", source), "Built-in variable ${workspace} is unavailable")
        # Explicit ROOT bypasses the ignored routing expression.
        ok(cli("docker", "setup", source, "-r", self.ws))
        self.assertFalse(odt._read_ini(self.ws / "odoo-project.ini").has_section("workspace"))

    def test_builtin_variables_in_local_ini_without_separate_workspace(self):
        path = self.project(DEFAULT_INI + "[vars]\nwhere = ${cwd}\n"
                            "same = ${workspace}\nsource = ${project}\n"
                            "literal = \\${project}\n"
                            "nested_literal = \\${outer${project}}\n")
        ok(cli("docker", "setup", path, cwd=self.root))
        cp = odt._read_ini(path)
        self.assertEqual(cp.get("vars", "where"), str(self.root.resolve()))
        self.assertEqual(cp.get("vars", "source"), str(self.ws.resolve()))
        self.assertEqual(cp.get("vars", "same"), str(self.ws.resolve()))
        self.assertEqual(cp.get("vars", "literal"), "${project}")
        self.assertEqual(cp.get("vars", "nested_literal"), "${outer${project}}")
        before = path.read_bytes()
        output = ok(cli("docker", "setup", cwd=self.ws))
        self.assertNotIn("Saved effective configuration:", output)
        self.assertEqual(path.read_bytes(), before)

    def test_builtin_variables_in_remote_primary_ini(self):
        repository = self.root / "ini-repo"
        repository.mkdir()
        git(repository, "init", "-q", "-b", "main")
        ini = repository / "project.ini"
        ini.write_text(DEFAULT_INI + "[vars]\nwhere = ${workspace}\ninvocation = ${cwd}\n", encoding="utf-8")
        git(repository, "add", ".")
        git(repository, "commit", "-qm", "paths")
        url = "git+" + repository.resolve().as_uri() + "//project.ini?ref=main"
        output = ok(cli("docker", "setup", url, "-r", self.ws, cwd=self.root))
        self.assertIn("${project}: <unavailable>", output)
        cp = odt._read_ini(self.ws / "odoo-project.ini")
        self.assertEqual(cp.get("vars", "where"), str(self.ws.resolve()))
        self.assertEqual(cp.get("vars", "invocation"), str(self.root.resolve()))
        effective = self.ws / "odoo-project.ini"
        before = effective.read_bytes()
        ini.write_text(DEFAULT_INI + "[vars]\nwhere = ${project}\n", encoding="utf-8")
        git(repository, "add", ".")
        git(repository, "commit", "-qm", "unavailable project")
        fails(cli("docker", "setup", url, "-r", self.ws), "Built-in variable ${project} is unavailable")
        self.assertEqual(effective.read_bytes(), before)

    def test_declared_workspace_root_same_file_and_absolute_path(self):
        for workflow in ("docker", "venv"):
            with self.subTest(workflow=workflow):
                project = self.root / workflow
                project.mkdir()
                source = self.project(DEFAULT_INI + "[workspace]\nroot = .\n[config]\ndb_name = test_db\n", where=project)
                local = project / "local.ini"
                local.write_text("[workspace]\nroot = ignored\n[config]\nhttp_port = 8072\n", encoding="utf-8")
                ok(cli(workflow, "setup", "-i", local.name, cwd=project))
                self.assertEqual(odt._read_ini(source).get("workspace", "root"), ".")
                self.assertFalse((project / "ignored").exists())
                absolute = self.root / (workflow + "-absolute")
                source.write_text(DEFAULT_INI + f"[workspace]\nroot = {absolute.as_posix()}\n", encoding="utf-8")
                ok(cli(workflow, "setup", source, cwd=self.ws))
                self.assertTrue((absolute / "odoo-project.ini").is_file())
                self.assertNotIn("[workspace]", (absolute / "odoo-project.ini").read_text(encoding="utf-8"))

    def test_setup_materializes_local_source_and_reuses_effective_ini(self):
        for workflow in ("docker", "venv"):
            with self.subTest(workflow=workflow):
                workspace = self.root / workflow
                workspace.mkdir()
                base = workspace / "odoo-project-base.ini"
                base.write_text(DEFAULT_INI + "[config]\ndb_name = base_db\nhttp_port = 8071\n", encoding="utf-8")
                original = base.read_bytes()
                effective = workspace / "odoo-project.ini"
                output = ok(cli(workflow, "setup", base.name, cwd=workspace))
                self.assertIn(f"Loading project configuration: {base.resolve()}", output)
                self.assertIn(f"Saved effective configuration: {effective.resolve()}", output)
                self.assertIn(f"Effective configuration: {effective.resolve()}", output)
                self.assertIn(f"layer #1: {base.resolve()}", output)
                self.assertNotIn("other INI files exist", output)
                self.assertEqual(original, base.read_bytes())
                if workflow == "docker":
                    self.assertTrue(effective.read_bytes().startswith(original))
                    self.assertRegex(effective.read_text(), r"(?m)^project_name = [a-z0-9_-]+$")
                    self.assertIn('"8071:8069"', (workspace / "compose.yaml").read_text(encoding="utf-8"))
                else:
                    self.assertEqual(original, effective.read_bytes())
                    self.assertIn("http_port = 8071", (workspace / "odoo-configs/odoo-server.conf").read_text(encoding="utf-8"))

                local = workspace / "odoo-project.override.ini"
                local.write_text("[config]\ndb_name = local_db\n", encoding="utf-8")
                extra = workspace / "extra.ini"
                extra.write_text("[config]\nhttp_port = 8072\n", encoding="utf-8")
                local_original = local.read_bytes()
                extra_original = extra.read_bytes()
                output = ok(cli(workflow, "setup", base.name, "-i", local.name, "-i", extra.name, cwd=workspace))
                labels = [f"Loading project configuration: {base.resolve()}",
                          f"Including configuration: {local.resolve()}",
                          f"Including configuration: {extra.resolve()}",
                          f"Saved effective configuration: {effective.resolve()}"]
                self.assertEqual(sorted(output.index(label) for label in labels),
                                 [output.index(label) for label in labels])
                for index, path in enumerate((base, local, extra), start=1):
                    self.assertIn(f"layer #{index}: {path.resolve()}", output)
                self.assertEqual(original, base.read_bytes())
                self.assertEqual(local_original, local.read_bytes())
                self.assertEqual(extra_original, extra.read_bytes())
                self.assertIn("db_name = local_db", effective.read_text(encoding="utf-8"))
                self.assertIn("http_port = 8072", effective.read_text(encoding="utf-8"))
                before = effective.read_bytes()
                local.write_text("[config]\ndb_name = changed_db\n", encoding="utf-8")
                output = ok(cli(workflow, "setup", workspace, cwd=workspace))
                self.assertIn(f"Using existing workspace configuration: {effective.resolve()}", output)
                self.assertIn(f"layer #1: {effective.resolve()}", output)
                self.assertNotIn("Including configuration:", output)
                self.assertNotIn("Saved effective configuration:", output)
                self.assertNotIn("other INI files exist", output)
                self.assertEqual(before, effective.read_bytes())
                # Explicitly reapplying layers refreshes changes; omitting a layer removes its overrides.
                ok(cli(workflow, "setup", base.name, "-i", local.name, cwd=workspace))
                self.assertIn("db_name = changed_db", effective.read_text(encoding="utf-8"))
                self.assertIn("http_port = 8071", effective.read_text(encoding="utf-8"))
                ok(cli(workflow, "setup", base.name, cwd=workspace))
                self.assertIn("db_name = base_db", effective.read_text(encoding="utf-8"))
                self.assertEqual(original, base.read_bytes())

    def test_setup_requires_existing_ini_when_no_source_is_given(self):
        for workflow in ("docker", "venv"):
            with self.subTest(workflow=workflow):
                workspace = self.root / workflow
                workspace.mkdir()
                base = workspace / "base.ini"
                base.write_text(DEFAULT_INI, encoding="utf-8")
                effective = workspace / "odoo-project.ini"
                missing = f"Project configuration not found: {effective.resolve()}"
                fails(cli(workflow, "setup", "-r", workspace, "--sync"), missing)
                fails(cli(workflow, "setup", cwd=workspace), missing)
                fails(cli(workflow, "setup", workspace, "--sync"), missing)
                fails(cli(workflow, "setup", workspace, "-i", base), missing)
                fails(cli(workflow, "setup", "-i", base, "-r", workspace), missing)
                self.assertEqual(list(workspace.iterdir()), [base])
                absent = workspace / "missing"
                fails(cli(workflow, "setup", "-r", absent), "Project configuration not found:")
                fails(cli(workflow, "setup", absent), "INI file does not exist:")
                self.assertFalse(absent.exists())
                ok(cli(workflow, "setup", base, "-r", workspace))
                before = effective.read_bytes()
                output = ok(cli(workflow, "setup", "-r", workspace))
                self.assertIn(f"Using existing workspace configuration: {effective.resolve()}", output)
                self.assertNotIn("Saved effective configuration:", output)
                self.assertEqual(before, effective.read_bytes())
                output = ok(cli(workflow, "setup", workspace))
                self.assertIn(f"Using existing workspace configuration: {effective.resolve()}", output)
                self.assertNotIn("Saved effective configuration:", output)
                self.assertEqual(before, effective.read_bytes())
                ok(cli(workflow, "setup", workspace, "-S", "config:db_name=override_db"))
                self.assertIn("db_name = override_db", effective.read_text(encoding="utf-8"))
                extra = workspace / "extra.ini"
                extra.write_text("[config]\nhttp_port = 8072\n", encoding="utf-8")
                ok(cli(workflow, "setup", workspace, "-i", extra))
                self.assertIn("http_port = 8072", effective.read_text(encoding="utf-8"))
                self.assertIn("db_name = override_db", effective.read_text(encoding="utf-8"))

    def test_explicit_invalid_source_does_not_replace_effective_ini(self):
        effective = self.project(DEFAULT_INI + "[config]\ndb_name = good_db\n")
        before = effective.read_bytes()
        base = self.ws / "bad.ini"
        base.write_text(DEFAULT_INI + "[docker]\nrestart = invalid\n", encoding="utf-8")
        for workflow in ("docker", "venv"):
            with self.subTest(workflow=workflow):
                output = fails(cli(workflow, "setup", base.name, cwd=self.ws))
                self.assertIn(f"Loading project configuration: {base.resolve()}", output)
                self.assertNotIn("Saved effective configuration:", output)
                self.assertEqual(before, effective.read_bytes())

    def test_invalid_include_leaves_effective_ini_unchanged(self):
        effective = self.project(DEFAULT_INI + "[config]\ndb_name = good_db\n")
        before = effective.read_bytes()
        local = self.root / "local.ini"
        local.write_text("[docker]\nrestart = invalid\n", encoding="utf-8")
        for workflow in ("docker", "venv"):
            with self.subTest(workflow=workflow):
                fails(cli(workflow, "setup", self.ws, "-i", local))
                self.assertEqual(effective.read_bytes(), before)
                ok(cli(workflow, "setup", self.ws, "-i", local, "-S", "docker:restart=no"))
                effective.write_bytes(before)
                local.write_text("[vars]\nlabel = local\n", encoding="utf-8")
                fails(cli(workflow, "setup", self.ws, "-i", local, "-S", "docker:restart=invalid"))
                self.assertEqual(effective.read_bytes(), before)
                local.write_text("[docker]\nrestart = invalid\n", encoding="utf-8")

    def test_invalid_effective_ini_reports_cli_error(self):
        self.project(DEFAULT_INI + "[workspace]\nroot = workspace\n", where=self.root)
        (self.ws / "odoo-project.ini").write_text("invalid INI\n", encoding="utf-8")
        for workflow in ("docker", "venv"):
            for args in ((), ("-r", self.ws)):
                with self.subTest(workflow=workflow, args=args):
                    output = fails(cli(workflow, "status", *args, cwd=self.root),
                                   "Failed to read project configuration:")
                    self.assertNotIn("Traceback", output)

    def test_layers_apply_in_order_then_cli_overrides(self):
        base = self.root / "base.ini"
        base.write_text(DEFAULT_INI + "[config]\ndb_name = base_db\n[docker]\nrestart = unless-stopped\n")
        extra = self.root / "extra.ini"
        extra.write_text("[config]\ndb_name = second_db\n[docker]\nrestart = always\n")
        ok(cli("venv", "setup", base, "-i", extra, "--root", self.ws, "--no-provisioning-log"))
        source = (self.ws / "odoo-project.ini").read_text()
        self.assertIn("db_name = second_db", source)
        self.assertIn("restart = always", source)
        ok(cli("venv", "setup", base, "-i", extra, "--root", self.ws, "--no-provisioning-log", "-S", "docker:restart=no", "--set", "config:db_name=cli_db"))
        source = (self.ws / "odoo-project.ini").read_text()
        self.assertIn("db_name = cli_db", source)
        self.assertIn("restart = no", source)
        self.assertTrue((self.ws / ".odt-env/last-source-project.d").is_dir())


    def test_invalid_overrides_leave_project_unchanged(self):
        path = self.project(DEFAULT_INI + "[config]\ndb_name = good_db\n")
        before = path.read_bytes()
        for args in (
            ("--set", "docker:restart=invalid"),
            ("--set", "docker:odoo_cpus=-1"),
            ("--set", "docker:not_a_supported_key=123"),
            ("--set", "config:addons_path=unsafe"),
            ("--set", "malformed"),
            ("-e", "malformed"),
        ):
            with self.subTest(args=args):
                fails(self.invoke("venv", "setup", "--no-provisioning-log", *args))
                self.assertEqual(path.read_bytes(), before)


    def test_ini_interpolation_preserves_literals(self):
        self.project(
            DEFAULT_INI + "[vars]\nn = 96\n"
            "[config]\n"
            "dbfilter = ^db${vars:n}$\n"
            "price = $100\n"
            "path_text = $HOME/odoo\n"
            "escaped = \\${vars:n}\n"
        )
        self.setup_ws("venv")
        resolved = (self.ws / ".odt-env/last-resolved-project.ini").read_text()
        self.assertIn("dbfilter = ^db96$", resolved)
        self.assertIn("price = $100", resolved)
        self.assertIn("path_text = $HOME/odoo", resolved)
        self.assertIn(r"escaped = \${vars:n}", resolved)
        self.setup_ws("venv", "-e", "n=97")
        self.assertIn("dbfilter = ^db97$", (self.ws / "odoo-configs/odoo-server.conf").read_text())
        self.assertIn("dbfilter = ^db${vars:n}$", (self.ws / "odoo-project.ini").read_text())


    def test_comments_unicode_and_crlf_are_preserved(self):
        text = "# príklad\r\n[odoo]\r\nversion = 19.0\r\n\r\n[docker]\r\n# keep this comment\r\nrestart = always\r\n"
        self.project(text)
        self.setup_ws("docker", "--set", "docker:restart=no")
        content = (self.ws / "odoo-project.ini").read_bytes()
        self.assertIn("# príklad".encode(), content)
        self.assertIn(b"# keep this comment", content)
        self.assertIn(b"\r\n", content)
        self.assertNotIn(b"\n", content.replace(b"\r\n", b""))


    def test_git_ini_source_and_refresh(self):
        repository = self.root / "ini-repo"
        repository.mkdir()
        git(repository, "init", "-q", "-b", "main")
        ini = repository / "project.ini"
        ini.write_text("# template comment\n" + DEFAULT_INI + "[docker]\nrestart = unless-stopped\n")
        git(repository, "add", ".")
        git(repository, "commit", "-qm", "fixture")
        url = "git+" + repository.resolve().as_uri() + "//project.ini?ref=main"
        ok(cli("venv", "setup", url, "--root", self.ws, "--set", "docker:restart=no", "--no-provisioning-log"))
        project = (self.ws / "odoo-project.ini").read_text()
        self.assertIn("# template comment", project)
        self.assertIn("restart = no", project)
        self.assertIn("restart = unless-stopped", ini.read_text())
        ok(cli("venv", "setup", url, "--root", self.ws, "--no-provisioning-log"))
        self.assertIn("restart = unless-stopped", (self.ws / "odoo-project.ini").read_text())


    def test_http_ini_source_and_refresh(self):
        document = self.root / "served"
        document.mkdir()
        ini = document / "project.ini"
        ini.write_text("# template comment\n" + DEFAULT_INI + "[docker]\nrestart = unless-stopped\n")
        class Handler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kw):
                super().__init__(*args, directory=str(document), **kw)

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/project.ini"
        ok(cli("venv", "setup", url, "--root", self.ws, "--set", "docker:restart=no", "--no-provisioning-log"))
        self.assertIn("restart = no", (self.ws / "odoo-project.ini").read_text())
        self.assertIn("restart = unless-stopped", ini.read_text())
        ok(cli("venv", "setup", url, "--root", self.ws, "--no-provisioning-log"))
        self.assertIn("restart = unless-stopped", (self.ws / "odoo-project.ini").read_text())


    def test_success_manifest_and_last_run(self):
        self.project()
        ok(self.invoke("venv", "setup"))
        state = self.ws / ".odt-env/last-provisioning.json"
        self.assertTrue(state.is_file())
        self.assertEqual(__import__("json").loads(state.read_text())["status"], "success")
        output = ok(self.invoke("venv", "setup", "--show-last-run"))
        self.assertIn("success", output)
        self.assertIn(state.read_text(encoding="utf-8"), ok(cli("venv", "setup", self.ws, "--show-last-run")))


@pytest.mark.parametrize("option,expected", [("", "."), ("subdirectory = .\n", "."),
    ("subdirectory =\n", "."), ("subdirectory = ./src/addons/\n", "src/addons")])
def test_subdirectory_default_and_normalization(tmp_path, option, expected):
    ini = write_addon_project(tmp_path, "repo = example.git\nbranch = main\n" + option)
    cfg = odt.load_project_config(ini, log_resolved=False)
    assert cfg.addons["company"].subdirectory == expected


@pytest.mark.parametrize("value", ["../addons", "src/../addons", "/addons", "//host/share",
    "C:/addons", "C:addons", r"src\addons", "src/.. /addons", "src/addons."])
def test_unsafe_subdirectory(tmp_path, value):
    ini = write_addon_project(tmp_path, f"repo = example.git\nbranch = main\nsubdirectory = {value}\n")
    with pytest.raises(Exception, match="Invalid option 'subdirectory'"):
        odt.load_project_config(ini, log_resolved=False)


@pytest.mark.parametrize("kind", ["missing", "file"])
def test_subdirectory_must_be_existing_directory(tmp_path, kind):
    source = tmp_path / "odoo-addons/company"
    source.mkdir(parents=True)
    if kind == "file":
        (source / "addons").touch()
    ini = write_addon_project(tmp_path, "repo = example.git\nbranch = main\nsubdirectory = addons\n")
    cfg = odt.load_project_config(ini, log_resolved=False)
    with pytest.raises(Exception, match="Addon subdirectory.*(does not exist|not a directory)"):
        odt._resolve_addon_modules_path(odt.Layout.from_root(tmp_path), "company", cfg.addons["company"])


@pytest.mark.skipif(os.name == "nt", reason="Windows symlinks require developer-mode privileges")
def test_subdirectory_symlink_escape(tmp_path):
    source = tmp_path / "odoo-addons/company"
    source.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (source / "addons").symlink_to(outside, target_is_directory=True)
    ini = write_addon_project(tmp_path, "repo = example.git\nbranch = main\nsubdirectory = addons\n")
    cfg = odt.load_project_config(ini, log_resolved=False)
    with pytest.raises(Exception, match="Unsafe subdirectory"):
        odt._resolve_addon_modules_path(odt.Layout.from_root(tmp_path), "company", cfg.addons["company"])


@pytest.mark.parametrize("value", ["src/addons", ".", ""])
def test_local_path_rejects_subdirectory(tmp_path, value):
    ini = write_addon_project(tmp_path, f"path = local\nsubdirectory = {value}\n")
    with pytest.raises(Exception, match="'subdirectory' can only be used with 'repo'"):
        odt.load_project_config(ini, log_resolved=False)


def test_subdirectory_requires_repo(tmp_path):
    ini = write_addon_project(tmp_path, "subdirectory = src/addons\n")
    with pytest.raises(Exception, match="'subdirectory' can only be used with 'repo'"):
        odt.load_project_config(ini, log_resolved=False)


def test_local_path_rejects_subdirectory_override(tmp_path):
    make_nested_addons(tmp_path / "local")
    write_addon_project(tmp_path, "path = local/src/addons\n")
    fails(cli("docker", "setup", tmp_path / "odoo-project.ini", "--root", tmp_path,
              "--set", "addons.company:subdirectory=src/addons",
              "--no-provisioning-log"), "'subdirectory' can only be used with 'repo'")


def test_git_url_credentials_are_redacted_from_logs_and_reports(tmp_path):
    project = tmp_path / "project"
    ok(cli("docker", "init", project))
    urls = ("https://audit-user:private-password@example.com/odoo.git",
            "https://private-token@example.com/addons.git")
    output = ok(cli("docker", "setup", "--set", f"odoo:repo={urls[0]}",
                    f"-emirror={urls[1]}", cwd=project))
    state = project / "workspace/.odt-env"
    report = json.loads((state / "last-provisioning.json").read_text(encoding="utf-8"))
    resolved = Path(report["artifacts"]["resolved_ini"]).read_text(encoding="utf-8")
    for text in (output, json.dumps(report), resolved):
        assert all(secret not in text for secret in ("audit-user", "private-password", "private-token"))
        assert "https://******@example.com/" in text
    effective = (project / "workspace/odoo-project.ini").read_text(encoding="utf-8")
    assert all(url in effective for url in urls)  # Actual configuration is not altered.


@pytest.mark.parametrize("workflow", ["docker", "venv"])
def test_system_parameters_layers_and_overrides(tmp_path, workflow):
    project = tmp_path / "project"
    ok(cli(workflow, "init", project, "--set", "system_parameters:web.base.url=x"))
    source = project / "odoo-project.ini"
    source.write_text(source.read_text(encoding="utf-8") + "\n[vars]\nbase_url = https://example.test\n", encoding="utf-8")
    layer = project / "odoo-project.override.ini"
    layer.write_text("[system_parameters]\nweb.base.url = ${vars:base_url}\nreport.url = local-only-value\n", encoding="utf-8")
    output = ok(cli(workflow, "setup", "-i", layer, "--set", "system_parameters:custom.setting=override-private-value", cwd=project))
    workspace = project / "workspace"
    cp = odt._read_ini(workspace / "odoo-project.ini")
    assert cp.get("system_parameters", "web.base.url") == "https://example.test"
    assert cp.get("system_parameters", "report.url") == "local-only-value"
    assert cp.get("system_parameters", "custom.setting") == "override-private-value"
    report = json.loads((workspace / ".odt-env/last-provisioning.json").read_text(encoding="utf-8"))
    resolved = Path(report["artifacts"]["resolved_ini"]).read_text(encoding="utf-8")
    for text in (output, json.dumps(report), resolved):
        assert "local-only-value" not in text
        assert "override-private-value" not in text
    assert "custom.setting" in resolved and "******" in resolved
    conf = workspace / ("docker/local/configs/odoo.conf" if workflow == "docker" else "odoo-configs/odoo-server.conf")
    assert "custom.setting" not in conf.read_text(encoding="utf-8")


def test_explicit_ini_keys_exclude_defaults():
    cp = configparser.ConfigParser()
    cp.read_string("[DEFAULT]\nshared = x\n[config]\ndb_name = test_db\n")
    assert list(odt._explicit_ini_keys(cp, "config")) == ["db_name"]
    assert odt._parse_odoo_config(cp) == {"db_name": "test_db"}
    assert list(odt._explicit_ini_keys(cp, "missing")) == []


def test_parse_project_sections(tmp_path):
    cfg = project(tmp_path, "\n[virtualenv]\nrequirements = demo==1\n"
                  "[addons.example]\nrepo = https://example.com/repo.git\nbranch = 19.0\n"
                  "[docker.share.logs]\nsource = ./logs\ntarget = /mnt/logs\n"
                  "[config]\ndb_name = example\n")
    assert cfg.odoo.branch == "19.0"
    assert cfg.virtualenv.explicit_requirements == ["demo==1"]
    assert cfg.addons["example"].branch == "19.0"
    assert cfg.docker.shares["logs"].target == "/mnt/logs"
    assert cfg.config == {"db_name": "example"}


@pytest.mark.parametrize("name,valid", [("a_1-b.c", True), ("a" * 63, True),
    ("a" * 64, False), ("", False), ("../db", False), ("a/b", False), ("ž", False)])
def test_db_name_validation(name, valid):
    assert odt._valid_db_name(name) is valid
    if valid:
        assert odt._validate_db_name(name) == name
    else:
        with pytest.raises(Exception, match="Invalid.*db_name"):
            odt._validate_db_name(name)


def test_db_name_default_policies(tmp_path):
    cfg = project(tmp_path)
    assert odt._docker_default_db_name(cfg) == "odoo"
    with pytest.raises(Exception, match="Native database commands require"):
        odt._native_default_db_name(cfg)


@pytest.mark.parametrize("workflow", ["docker", "venv"])
def test_automatic_override_configuration(tmp_path, workflow):
    base = tmp_path / "odoo-project.ini"
    base.write_text(DEFAULT_INI + "[workspace]\nroot = workspace\n"
                    "[vars]\nport = 8069\n[config]\ndb_name = base_db\n"
                    "http_port = ${vars:port}\n", encoding="utf-8")
    override = tmp_path / "odoo-project.override.ini"
    override.write_text("[workspace]\nroot = ignored\n[vars]\nport = 8070\n"
                        "[config]\ndb_name = override_db\n", encoding="utf-8")
    prod = tmp_path / "odoo-project.prod.ini"
    prod.write_text("[config]\ndb_name = prod_db\n", encoding="utf-8")
    original = {p: p.read_bytes() for p in (base, override, prod)}
    workspace = tmp_path / "workspace"
    effective = workspace / "odoo-project.ini"
    for args, db, port, layers in (
        ((), "override_db", "8070", (override,)),
        (("-i", override), "override_db", "8070", (override,)),
        ((base,), "base_db", "8069", ()),
        (("-i", prod), "prod_db", "8069", (prod,)),
        (("-i", override, "-i", prod), "prod_db", "8070", (override, prod)),
        (("-e", "port=8071", "-S", "config:db_name=cli_db"), "cli_db", "8071", (override,)),
    ):
        output = ok(cli(workflow, "setup", *args, cwd=tmp_path))
        cp = odt._read_ini(effective)
        assert cp.get("config", "db_name") == db
        assert cp.get("config", "http_port") == port
        assert output.count("Including configuration:") == len(layers)
        for layer in layers:
            assert f"Including configuration: {layer.resolve()}" in output
        assert not (tmp_path / "ignored").exists()
    before = effective.read_bytes()
    ok(cli(workflow, "setup", workspace, cwd=tmp_path))
    assert effective.read_bytes() == before
    for path, content in original.items():
        assert path.read_bytes() == content
    override.unlink()
    output = ok(cli(workflow, "setup", cwd=tmp_path))
    assert "Including configuration:" not in output
    assert odt._read_ini(effective).get("config", "http_port") == "8069"


@pytest.mark.parametrize("workflow", ["docker", "venv"])
def test_automatic_override_uses_selected_root(tmp_path, workflow):
    root = tmp_path / "selected"
    root.mkdir()
    base = root / "odoo-project.ini"
    base.write_text(DEFAULT_INI + "[config]\ndb_name = base_db\n", encoding="utf-8")
    (tmp_path / "odoo-project.override.ini").write_text("[config]\ndb_name = wrong_db\n", encoding="utf-8")
    override = root / "odoo-project.override.ini"
    override.write_text("[config]\ndb_name = selected_db\n", encoding="utf-8")
    output = ok(cli(workflow, "setup", "-r", root, cwd=tmp_path))
    assert f"Including configuration: {override.resolve()}" in output
    assert odt._read_ini(base).get("config", "db_name") == "selected_db"
