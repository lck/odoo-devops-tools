"""Docker workspace generation, command forwarding and real integrations."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import unittest
from unittest.mock import patch

import pytest

from odoo_devops_tools import odoo_compose as odt
from tests.common import DEFAULT_INI, WorkspaceTest, cli, fails, ok, project
from tests.integration_support import (
    cli as e2e_cli, execute, expect_modules, require, run_scenario, write_ini,
)


class DockerGeneration(WorkspaceTest):

    def setUp(self):
        super().setUp()
        self.project()

    def test_invalid_docker_images(self):
        for value in ("odoo:19 RUN echo INJECTED", "odoo:19\\RUN", "odoo:19\nRUN echo INJECTED"):
            with self.subTest(image=value):
                fails(self.invoke("docker", "setup", "--no-provisioning-log", "--set", f"docker:base_image={value}"), "Invalid option 'base_image'")

    def test_explicit_compose_project_name(self):
        self.project(DEFAULT_INI + "[docker]\nproject_name = test96\n")
        self.setup_ws("docker")
        compose = self.ws / "compose.yaml"
        self.assertIn('\nname: "test96"\n', compose.read_text())
        self.setup_ws("docker", "--sync")
        self.assertIn('\nname: "test96"\n', compose.read_text())
        self.assertIn("project_name = test96", (self.ws / "odoo-project.ini").read_text())

    def test_compose_project_name_override_and_empty_value(self):
        self.setup_ws("docker", "--set", "docker:project_name=my-project_2")
        compose = self.ws / "compose.yaml"
        ini = self.ws / "odoo-project.ini"
        original = (ini.read_bytes(), compose.read_bytes())
        for name in ("123", "null"):
            with self.subTest(name=name):
                fails(self.invoke("docker", "setup", "--set", f"docker:project_name={name}"),
                      "Docker Compose project name mismatch")
                self.assertEqual((ini.read_bytes(), compose.read_bytes()), original)
        self.setup_ws("docker", "--set", "docker:project_name=")
        self.assertIn("project_name = my-project_2", ini.read_text())
        self.assertIn('name: "my-project_2"', compose.read_text())

    def test_explicit_compose_name_on_first_setup(self):
        for name in ("123", "null"):
            with self.subTest(name=name):
                workspace = self.root / name
                self.project(where=workspace)
                ok(self.invoke("docker", "setup", "--set", f"docker:project_name={name}", root=workspace))
                self.assertIn(f'name: "{name}"', (workspace / "compose.yaml").read_text())

    def test_existing_generated_name_is_saved_on_upgrade(self):
        self.setup_ws("docker")
        ini = self.ws / "odoo-project.ini"
        compose = self.ws / "compose.yaml"
        name = re.search(r"^project_name = (.+)$", ini.read_text(), re.M)[1]
        # Simulate the old version: generated name in Compose, absent from INI.
        ini.write_text(DEFAULT_INI)
        compose.write_text(compose.read_text().replace(f'name: "{name}"', f"name: {name}"))
        self.setup_ws("docker")
        self.assertIn(f"project_name = {name}", ini.read_text())
        self.assertIn(f'name: "{name}"', compose.read_text())

    def test_generated_compose_project_name_persisted_after_move_and_refresh(self):
        self.setup_ws("docker")
        ini = self.ws / "odoo-project.ini"
        name = re.search(r"^project_name = (.+)$", ini.read_text(), re.M)[1]
        moved = self.root / "moved"
        self.ws.rename(moved)
        self.ws = moved
        external = self.project(DEFAULT_INI, self.root / "external")
        ok(cli("docker", "setup", external, "--root", moved))
        self.assertIn(f"project_name = {name}", (moved / ini.name).read_text())
        self.assertIn(f'name: "{name}"', (moved / "compose.yaml").read_text())
        self.assertEqual(external.read_text(), DEFAULT_INI)

    def test_legacy_compose_name_requires_explicit_configuration(self):
        ini = self.ws / "odoo-project.ini"
        compose = self.ws / "compose.yaml"
        for content in ("name: 'legacy' # comment\nservices: {}\n", "services: {}\n"):
            with self.subTest(content=content):
                ini.write_text(DEFAULT_INI)
                compose.write_text(content)
                original = (ini.read_bytes(), compose.read_bytes())
                expected = "legacy" if content.startswith("name:") else "workspace"
                fails(self.invoke("docker", "setup"), f"Set [docker] project_name = {expected}")
                fails(self.invoke("docker", "up"), "Docker Compose project name mismatch")
                self.assertEqual((ini.read_bytes(), compose.read_bytes()), original)
                self.setup_ws("docker", "--set", f"docker:project_name={expected}")
                self.assertIn(f'name: "{expected}"', compose.read_text())

    def test_project_name_mismatch_from_external_and_included_ini(self):
        self.setup_ws("docker", "--set", "docker:project_name=original")
        ini = self.ws / "odoo-project.ini"
        compose = self.ws / "compose.yaml"
        original = (ini.read_bytes(), compose.read_bytes())
        external = self.project(DEFAULT_INI + "[docker]\nproject_name = other\n", self.root / "external")
        layer = self.root / "layer.ini"
        layer.write_text("[docker]\nproject_name = other\n")
        for args in ((external,), (ini, "-i", layer)):
            with self.subTest(args=args):
                fails(cli("docker", "setup", *args, "--root", self.ws),
                      "Set [docker] project_name = original")
                self.assertEqual((ini.read_bytes(), compose.read_bytes()), original)
        layer.write_text("[docker]\nproject_name =\n")
        ok(cli("docker", "setup", ini, "-i", layer, "--root", self.ws))
        self.assertIn("project_name = original", ini.read_text())

    def test_quoted_compose_key_and_unsupported_yaml(self):
        ini = self.ws / "odoo-project.ini"
        compose = self.ws / "compose.yaml"
        for content, message in (
                ('"name": "legacy"\nservices: {}\n', "Set [docker] project_name = legacy"),
                ('{name: legacy, services: {}}\n', "Cannot validate Docker Compose project name")):
            with self.subTest(content=content):
                compose.write_text(content)
                original = (ini.read_bytes(), compose.read_bytes())
                fails(self.invoke("docker", "setup"), message)
                self.assertEqual((ini.read_bytes(), compose.read_bytes()), original)

    def test_invalid_compose_project_names(self):
        self.setup_ws("docker")
        compose = self.ws / "compose.yaml"
        original = compose.read_bytes()
        for name in ("Test96", "-test96", "_test96", "test.96", "test 96", "test/96", "test\nservices: {}"):
            with self.subTest(name=name):
                fails(self.invoke("docker", "setup", "--set", f"docker:project_name={name}"), "Invalid option 'project_name'")
                self.assertEqual(compose.read_bytes(), original)
        self.project(DEFAULT_INI + "[docker]\nproject_name = Test96\n")
        fails(self.invoke("docker", "setup"), "Invalid option 'project_name'")
        self.assertEqual(compose.read_bytes(), original)

    def test_invalid_docker_resources(self):
        for value in ("odoo_cpus=0", "db_cpus=-1", "mailpit_cpus=nan", "odoo_mem_limit=-1g", "db_mem_limit=0", "mailpit_mem_limit=invalid"):
            with self.subTest(value=value):
                name = value.split("=")[0]
                fails(self.invoke("docker", "setup", "--no-provisioning-log", "--set", "docker:" + value), f"Invalid option '{name}'")

    def test_restart_policy_validation(self):
        for value in ("", "yes", "false", "on-fail", "always; echo BAD"):
            with self.subTest(value=value):
                fails(self.invoke("docker", "setup", "--no-provisioning-log", "--set", "docker:restart=" + value), "Invalid option 'restart'")
        for value in ("no", "always", "unless-stopped", "on-failure"):
            with self.subTest(value=value):
                self.setup_ws("docker", "--set", "docker:restart=" + value)
                content = (self.ws / "compose.yaml").read_text()
                self.assertIn("restart:", content)

    def test_docker_generation_and_mailpit(self):
        self.setup_ws("docker", "--set", "docker:mailpit_enabled=true", "--set", "docker:odoo_cpus=1.5", "--set", "docker:odoo_mem_limit=2g")
        for path in ("compose.yaml", "docker/local/Dockerfile", "docker/local/.dockerignore", "docker/local/configs/odoo.conf", "docker/local/requirements/all-requirements.in.txt"):
            self.assertTrue((self.ws / path).is_file(), path)
        compose = (self.ws / "compose.yaml").read_text()
        self.assertIn("mailpit", compose)
        self.assertIn("cpus", compose)
        self.assertIn("mem_limit", compose)
        self.assertFalse((self.ws / "venv").exists())

    def test_compose_provenance_and_stable_timestamp(self):
        self.project()
        self.setup_ws("docker")
        compose = self.ws / "compose.yaml"
        generated = compose.read_text()
        self.assertIn("# AUTO-GENERATED FILE - DO NOT EDIT MANUALLY", generated)
        self.assertIn("# Source: odoo-project.ini", generated)
        self.assertRegex(generated, r"# Source SHA256: [0-9a-f]{64}")
        self.assertRegex(generated, r"# Effective SHA256: [0-9a-f]{64}")
        compose.write_text(re.sub(r"^# Generated: .*", "# Generated: 2001-01-01T00:00:00Z", generated, flags=re.M))
        self.setup_ws("docker")
        self.assertIn("# Generated: 2001-01-01T00:00:00Z", compose.read_text())
        self.project(DEFAULT_INI + "# harmless source edit\n")
        self.setup_ws("docker")
        self.assertNotIn("# Generated: 2001-01-01T00:00:00Z", compose.read_text())
        self.assertIn(hashlib.sha256((self.ws / "odoo-project.ini").read_bytes()).hexdigest(), compose.read_text())

    def test_docker_custom_source_and_deploy_context(self):
        # Local sources are supported without downloading real Odoo/OCA repositories.
        odoo = self.root / "odoo"
        odoo.mkdir()
        (odoo / "odoo-bin").write_text("#!/usr/bin/env python3\n")
        (odoo / "requirements.txt").write_text("")
        addons = self.root / "addons"
        addons.mkdir()
        (addons / "sample").mkdir()
        (addons / "sample/__manifest__.py").write_text("{'name': 'sample'}")
        self.project(DEFAULT_INI + f"path = {odoo}\n[addons.local]\npath = {addons}\n[docker]\nodoo_source = workspace\n")
        self.setup_ws("docker", "--create-docker-deploy")
        for path in ("docker/deploy/Dockerfile", "docker/deploy/.dockerignore", "docker/deploy/requirements/all-requirements.in.txt"):
            self.assertTrue((self.ws / path).exists(), path)
        self.assertIn("COPY addons/", (self.ws / "docker/deploy/Dockerfile").read_text())


class DockerActions(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.project(DEFAULT_INI + "[config]\ndb_name = direct_test\n")
        folder = self.root / "bin"
        folder.mkdir()
        self.log = self.root / "log"
        if os.name != "nt":
            script = folder / "docker"
            script.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$ODT_DIRECT_LOG\"\ncase \"$*\" in\n  *\"SELECT datname FROM pg_database\"*) [ \"${ODT_MOCK_DB_EXISTS:-0}\" != 1 ] || echo direct_test ;;\n  *\"if [ -d\"*) [ \"${ODT_MOCK_FILESTORE_EXISTS:-0}\" != 1 ] && echo missing || echo exists ;;\nesac\nexit 0\n")
            script.chmod(0o755)
        else:
            stub = shutil.which("docker.exe")
            if not stub or "odt-mock-docker" not in Path(stub).parts:
                self.skipTest("Windows Docker mock is available in CI only")
        self.env = dict(ODT_DIRECT_LOG=str(self.log), PATH=str(folder) + os.pathsep + os.environ["PATH"])
        ok(cli("docker", "setup", self.ws / "odoo-project.ini", "--root", self.ws, "--no-provisioning-log", env=self.env))

    def run_cli(self, command, *args):
        return cli("docker", command, "--root", self.ws, *args, env=self.env)


    def test_run_shell_test_and_update_are_forwarded(self):
        ok(self.run_cli("run", "-i", "base", "--stop-after-init"))
        ok(self.run_cli("shell", "--no-http"))
        ok(self.run_cli("test", "-i", "base"))
        ok(self.run_cli("update", "--all"))
        calls = self.log.read_text()
        self.assertIn("compose run", calls)
        self.assertIn("-i base", calls)
        self.assertIn("--entrypoint odoo", calls)
        self.assertIn("click-odoo-update", calls)
        self.assertIn("--update-all", calls)
        self.assertIn("--test-enable", calls)


    def test_reject_missing_backup_before_any_docker_command(self):
        before = self.log.read_text() if self.log.exists() else ""
        fails(self.run_cli("restore-db", "does-not-exist.dump"), "backup not found")
        fails(self.run_cli("restore-filestore", "does-not-exist.tar.gz"), "backup not found")
        self.assertEqual(self.log.read_text() if self.log.exists() else "", before)


    def test_neutralize_runs_against_configured_database(self):
        self.env["ODT_MOCK_DB_EXISTS"] = "1"
        output = ok(self.run_cli("neutralize"))
        self.assertIn("Database neutralization completed: direct_test", output)
        self.assertIn("neutralize -c /etc/odoo/odoo.conf -d direct_test", self.log.read_text())


    def test_restore_database_requires_force_for_existing_database(self):
        dump = self.ws / "odoo-backups/test.dump"
        dump.parent.mkdir(parents=True, exist_ok=True)
        dump.write_bytes(b"fake pg dump")
        self.env["ODT_MOCK_DB_EXISTS"] = "1"
        fails(self.run_cli("restore-db", dump), "Use --force")
        calls = self.log.read_text()
        self.assertNotIn("dropdb", calls)
        ok(self.run_cli("restore-db", "--force", "--move", dump))
        calls = self.log.read_text()
        self.assertIn("dropdb", calls)
        self.assertIn("createdb", calls)
        self.assertIn("pg_restore", calls)


    def test_restore_filestore_requires_force(self):
        archive = self.ws / "odoo-backups/store.tar.gz"
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_bytes(b"fake tar archive")
        self.env["ODT_MOCK_FILESTORE_EXISTS"] = "1"
        fails(self.run_cli("restore-filestore", archive), "Use --force")
        ok(self.run_cli("restore-filestore", "--force", archive))
        self.assertIn("--entrypoint sh", self.log.read_text())


    def test_restic_requires_credentials_and_repository(self):
        fails(self.run_cli("backup-filestore-restic"), "RESTIC_REPOSITORY is not set")
        fails(cli("docker", "restic", "--root", self.ws, "snapshots", env=self.env), "RESTIC_REPOSITORY is not set")


    def test_restic_commands_forward_repository_safely(self):
        self.env.update(RESTIC_REPOSITORY=str(self.root / "restic"), RESTIC_PASSWORD="test-secret")
        ok(self.run_cli("backup-filestore-restic"))
        self.assertIn("--entrypoint restic", self.log.read_text())
        self.assertIn("RESTIC_REPOSITORY", self.log.read_text())
        self.env["ODT_MOCK_FILESTORE_EXISTS"] = "1"
        fails(self.run_cli("restore-filestore-restic", "latest"), "Use --force")
        ok(self.run_cli("restore-filestore-restic", "--force", "latest"))
        self.assertIn("restore latest:", self.log.read_text())

def docker(root: Path):
    """Build real local & deploy images; Odoo+OCA run against PostgreSQL."""
    ws = root / "docker"
    ws.mkdir()
    ini = write_ini(ws / "odoo-project.ini", native=False)
    ini.write_text(ini.read_text() + "\n[docker]\nmailpit_enabled = true\nmailpit_webui_port = 18025\n")
    network = "odt-e2e-" + str(os.getpid())
    db = network + "-db"
    image = network + "-deploy"
    try:
        e2e_cli("docker", "setup", ws / "odoo-project.ini", "--root", ws, "--sync", "addons", "--create-docker-deploy")
        require(ws / "odoo-addons/oca-web/.git")
        require(ws / "docker/local/Dockerfile")
        require(ws / "docker/deploy/Dockerfile")
        require(ws / "docker/deploy/addons/web_notify")
        require(ws / "docker/deploy/addons/helpdesk_mgmt")
        assert not (ws / "docker/local/addons").exists(), "Local mode should bind-mount addons"
        execute("docker", "compose", "config", "--quiet", cwd=ws)
        execute("docker", "compose", "build", "odoo", cwd=ws)
        (ws / "odoo-addons/oca-web/.ci-bind-check").write_text("mounted")
        execute("docker", "compose", "run", "--rm", "--no-deps", "--entrypoint", "sh", "odoo", "-c", "test -f /mnt/extra-addons/oca-web/.ci-bind-check", cwd=ws)
        execute("docker", "compose", "up", "-d", "db", "mailpit", cwd=ws)
        import urllib.request
        for _ in range(30):
            try:
                with urllib.request.urlopen("http://127.0.0.1:18025/readyz", timeout=2):
                    break
            except Exception:
                time.sleep(2)
        else:
            raise AssertionError("Mailpit failed to become ready")
        execute("docker", "compose", "run", "--rm", "--no-deps", "--entrypoint", "python3", "odoo", "-c", "import smtplib; s=smtplib.SMTP('mailpit',1025); s.sendmail('ci@example.test',['test@example.test'],'Subject: ODT integration\\r\\n\\r\\nmailpit test'); s.quit()", cwd=ws)
        with urllib.request.urlopen("http://127.0.0.1:18025/api/v1/messages") as response:
            assert b"ODT integration" in response.read(), "SMTP message not stored in Mailpit"
        execute("docker", "compose", "run", "--rm", "--no-deps", "--entrypoint", "python3", "odoo", "-c", "import poplib; p=poplib.POP3('mailpit',1110); p.user('odoo'); p.pass_('odoo'); assert p.stat()[0] > 0; p.quit()", cwd=ws)
        execute("docker", "compose", "restart", "mailpit", cwd=ws)
        for _ in range(30):
            try:
                with urllib.request.urlopen("http://127.0.0.1:18025/api/v1/messages", timeout=2) as response:
                    if b"ODT integration" in response.read():
                        break
            except Exception:
                pass
            time.sleep(2)
        else:
            raise AssertionError("Mailpit messages were lost after restart")
        execute("docker", "compose", "run", "--rm", "odoo", "--", "-c", "/etc/odoo/odoo.conf", "-d", "odoo", "-i", "web_notify,helpdesk_mgmt", "--without-demo=all", "--stop-after-init", cwd=ws)
        expect_modules(lambda sql: execute("docker", "compose", "exec", "-T", "db", "psql", "-U", "odoo", "-d", "odoo", "-tAc", sql, cwd=ws, capture=True).strip())
        # Apply system parameters to an initialized database, before starting Odoo.
        e2e_cli("docker", "setup", "--set", "system_parameters:odt.integration=first", cwd=ws)
        e2e_cli("docker", "set-system-parameters", cwd=ws)
        e2e_cli("docker", "setup", "--set", "system_parameters:odt.integration=O'Reilly", cwd=ws)
        e2e_cli("docker", "set-system-parameters", cwd=ws)
        e2e_cli("docker", "set-system-parameters", cwd=ws)
        assert execute("docker", "compose", "exec", "-T", "db", "psql", "-U", "odoo", "-d", "odoo", "-tAc",
                       "SELECT value FROM ir_config_parameter WHERE key='odt.integration'", cwd=ws, capture=True).strip() == "O'Reilly"
        execute("docker", "compose", "up", "-d", "--wait", "--wait-timeout", "240", "odoo", cwd=ws)
        execute("docker", "compose", "exec", "-T", "odoo", "click-odoo-update", "-c", "/etc/odoo/odoo.conf", "-d", "odoo", cwd=ws)
        # Real Docker backup and safe restoration, independent of the host PostgreSQL.
        execute("docker", "compose", "run", "--rm", "--no-deps", "--entrypoint", "sh", "odoo", "-c", "mkdir -p /var/lib/odoo/filestore/odoo && echo marker > /var/lib/odoo/filestore/odoo/ci-marker", cwd=ws)
        db_backup = ws / "odoo-backups/docker.dump"
        fs_backup = ws / "odoo-backups/docker.tar.gz"
        e2e_cli("docker", "backup-db", db_backup, cwd=ws)
        e2e_cli("docker", "backup-filestore", fs_backup, cwd=ws)
        require(db_backup)
        require(fs_backup)
        e2e_cli("docker", "setup", ws / "odoo-project.ini", "--root", ws, "--set", "config:db_name=odoo_restore")
        e2e_cli("docker", "restore-db", "--move", db_backup, cwd=ws)
        e2e_cli("docker", "restore-db", db_backup, cwd=ws, expect_failure=True)
        identity_query = "SELECT value FROM ir_config_parameter WHERE key='database.uuid'"
        original_identity = execute("docker", "compose", "exec", "-T", "db", "psql", "-U", "odoo", "-d", "odoo_restore", "-tAc", identity_query, cwd=ws, capture=True).strip()
        e2e_cli("docker", "restore-db", "--force", "--copy", db_backup, cwd=ws)
        copied_identity = execute("docker", "compose", "exec", "-T", "db", "psql", "-U", "odoo", "-d", "odoo_restore", "-tAc", identity_query, cwd=ws, capture=True).strip()
        assert original_identity and copied_identity and original_identity != copied_identity
        e2e_cli("docker", "restore-filestore", fs_backup, cwd=ws)
        e2e_cli("docker", "restore-filestore", fs_backup, cwd=ws, expect_failure=True)
        e2e_cli("docker", "restore-filestore", "--force", fs_backup, cwd=ws)
        restic_env = {"RESTIC_REPOSITORY": str(root / "restic"), "RESTIC_PASSWORD": "test-password", "RESTIC_HOST": "odoo-compose-ci"}
        e2e_cli("docker", "restic", "--root", ws, "init", env=restic_env)
        e2e_cli("docker", "backup-filestore-restic", cwd=ws, env=restic_env)
        e2e_cli("docker", "setup", ws / "odoo-project.ini", "--root", ws, "--set", "config:db_name=odoo_restic_restore")
        restic_env["RESTIC_SOURCE_DB_NAME"] = "odoo_restore"
        e2e_cli("docker", "restore-filestore-restic", "latest", cwd=ws, env=restic_env)
        e2e_cli("docker", "restore-filestore-restic", "latest", cwd=ws, env=restic_env, expect_failure=True)
        e2e_cli("docker", "restore-filestore-restic", "--force", "latest", cwd=ws, env=restic_env)
        execute("docker", "compose", "run", "--rm", "--no-deps", "--entrypoint", "sh", "odoo", "-c", "test -f /var/lib/odoo/filestore/odoo_restic_restore/ci-marker", cwd=ws)
        execute("docker", "build", "-t", image, ws / "docker/deploy")
        execute("docker", "run", "--rm", "--entrypoint", "sh", image, "-c", "test -d /mnt/extra-addons/web_notify && test -d /mnt/extra-addons/helpdesk_mgmt")
        # Verify the deploy image can initialize its own database, not just build.
        execute("docker", "network", "create", network)
        execute("docker", "run", "-d", "--name", db, "--network", network, "-e", "POSTGRES_DB=postgres", "-e", "POSTGRES_USER=odoo", "-e", "POSTGRES_PASSWORD=odoo", "postgres:16")
        for _ in range(30):
            ready = subprocess.run(["docker", "exec", db, "pg_isready", "-U", "odoo", "-d", "postgres"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
            if ready:
                break
            time.sleep(2)
        else:
            raise AssertionError("Deploy PostgreSQL did not become ready")
        execute("docker", "run", "--rm", "--network", network, "-e", f"HOST={db}", "-e", "PORT=5432", "-e", "USER=odoo", "-e", "PASSWORD=odoo", image, "--", "-d", "odoo_deploy", "-i", "web_notify,helpdesk_mgmt", "--without-demo=all", "--stop-after-init")
        expect_modules(lambda sql: execute("docker", "exec", db, "psql", "-U", "odoo", "-d", "odoo_deploy", "-tAc", sql).strip())
    finally:
        # Restic runs as root in Docker and creates 0700 directories on the host.
        # Give them back to the pytest user so the temporary workspace can be removed.
        restic_repo = root / "restic"
        if restic_repo.is_dir():
            subprocess.run(
                ["docker", "compose", "run", "--rm", "--no-deps", "-T",
                 "--user", "0:0", "-v", f"{restic_repo}:/odt-test-restic",
                 "--entrypoint", "sh", "odoo", "-c",
                 f"chown -R {os.getuid()}:{os.getgid()} /odt-test-restic"],
                cwd=ws, check=False,
            )
        # Cleanup always; preserve original failure when diagnostics also fail.
        for cmd in (("docker", "compose", "logs", "--no-color", "--tail=80"), ("docker", "compose", "down", "-v", "--remove-orphans")):
            subprocess.run(cmd, cwd=ws, check=False)
        subprocess.run(["docker", "rm", "-f", db], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        subprocess.run(["docker", "network", "rm", network], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    print("Docker integration passed", flush=True)


@pytest.mark.integration
def test_real_docker_workflow(linux_docker):
    """Real Docker + Odoo, OCA modules, Mailpit, backups, restores, Restic."""
    run_scenario(docker)


def test_render_dockerfile_matches_writer(tmp_path):
    cfg = project(tmp_path)
    kwargs = dict(has_constraints=True, has_build_constraints=True, include_addons=True, include_config=True)
    content = odt.render_dockerfile(cfg, **kwargs)
    assert "COPY requirements/constraints.txt" in content
    assert "COPY requirements/build-constraints.txt" in content
    path = odt.write_dockerfile(tmp_path, cfg, **kwargs)
    assert path.read_text(encoding="utf-8") == content


def test_docker_command_builder(tmp_path):
    cfg = project(tmp_path, "\n[config]\ndb_name = demo\n")
    with patch.object(odt, "_workspace_docker_command", return_value=["docker"]):
        cmd = odt._build_docker_odoo_command("test", cfg, argparse.Namespace(), ["-i", "base"])
        assert cmd == ["docker", "compose", "run", "--rm", "--no-deps", "-T", "odoo", "--", "-c",
                       "/etc/odoo/odoo.conf", "-d", "demo", "--test-enable", "--stop-after-init", "-i", "base"]
        cmd = odt._build_docker_odoo_command("update", cfg, argparse.Namespace(all=True), [])
        assert cmd[-1] == "--update-all"


def test_filestore_guard_keeps_docker_user_distinction(tmp_path):
    with patch.object(odt, "_workspace_docker_command", return_value=["docker"]), \
            patch.object(odt, "_workspace_command", return_value=b"exists") as run:
        with pytest.raises(odt._WorkspaceOperationError, match="Use --force"):
            odt._check_filestore_restore("docker", tmp_path, "db", "/path", False)
        assert "--user" not in run.call_args.args[0]
        odt._check_filestore_restore("docker", tmp_path, "db", "/path", True, user_args=("--user", "0:0"))
        cmd = run.call_args.args[0]
        assert cmd[cmd.index("--user") + 1] == "0:0"


def test_runtime_commands_reject_project_name_mismatch(tmp_path, caplog):
    ini = tmp_path / "odoo-project.ini"
    ini.write_text(DEFAULT_INI + "[docker]\nproject_name = other\n")
    compose = tmp_path / "compose.yaml"
    compose.write_text("name: original\nservices: {}\n")
    original = (ini.read_bytes(), compose.read_bytes())
    commands = [
        ("down",), ("start",), ("stop",), ("status",), ("run",), ("shell",), ("update",), ("test",),
        ("neutralize",), ("set-system-parameters",),
        ("backup-db",), ("restore-db", "backup.dump"),
        ("backup-filestore",), ("restore-filestore", "backup.tar.gz"),
        ("backup-filestore-restic",), ("restore-filestore-restic",), ("restic", "snapshots"),
    ]
    with patch.object(odt, "_workspace_docker_command") as docker, \
            patch.object(odt.subprocess, "run") as execute:
        for action, *args in commands:
            caplog.clear()
            with pytest.raises(SystemExit) as exc:
                odt.main(["docker", action, "--root", str(tmp_path), *args])
            assert exc.value.code == 1, action
            assert "Docker Compose project name mismatch" in caplog.text, action
            assert "Set [docker] project_name = original" in caplog.text, action
            assert (ini.read_bytes(), compose.read_bytes()) == original
            assert set(tmp_path.iterdir()) == {ini, compose}
        docker.assert_not_called()
        execute.assert_not_called()


@pytest.mark.parametrize("mode", ["explicit", "generated", "saved", "legacy"])
def test_runtime_project_name_validation_does_not_save_ini(tmp_path, mode):
    root = tmp_path / "workspace"
    root.mkdir()
    ini = root / "odoo-project.ini"
    compose = root / "compose.yaml"
    name = odt._generated_docker_project_name(root) if mode == "generated" else "workspace"
    ini.write_text(DEFAULT_INI if mode == "generated" else DEFAULT_INI + f"[docker]\nproject_name = {name}\n")
    compose.write_text("services: {}\n" if mode == "legacy" else f"name: {name}\nservices: {{}}\n")
    source = ini
    if mode == "saved":
        source = tmp_path / "external.ini"
        source.write_text(DEFAULT_INI + "[docker]\nproject_name =\n")
    original = (ini.read_bytes(), compose.read_bytes(), source.read_bytes())
    with patch.object(odt, "_workspace_command") as execute:
        if mode == "saved":
            # Explicit INI selection remains supported by non-lifecycle commands.
            parser = odt._build_odoo_parser("run", "odoo-compose")
            opts = parser.parse_args([str(source), "--root", str(root)])
            assert odt._existing_workspace(parser, opts, "docker") == (root.resolve(), source.resolve())
        assert odt._run_lifecycle_cli("docker", "status", ["--root", str(root)], "odoo-compose") == 0
        assert execute.call_args.args[0][-2:] == ["ps", "-a"]
        assert execute.call_args.args[1] == root.resolve()
    assert (ini.read_bytes(), compose.read_bytes(), source.read_bytes()) == original
    assert set(root.iterdir()) == {ini, compose}


def test_venv_ignores_docker_project_name_mismatch(tmp_path):
    (tmp_path / "odoo-project.ini").write_text(DEFAULT_INI + "[docker]\nproject_name = other\n")
    (tmp_path / "compose.yaml").write_text("name: original\nservices: {}\n")
    with patch.object(odt, "_run_native_lifecycle", return_value=0) as execute:
        assert odt._run_lifecycle_cli("venv", "status", ["--root", str(tmp_path)], "odoo-compose") == 0
        execute.assert_called_once()


@pytest.mark.parametrize("action, args, expected", [
    ("start", ["db", "odoo"], ["start", "db", "odoo"]),
    ("stop", ["odoo"], ["stop", "odoo"]),
    ("status", ["db"], ["ps", "-a", "db"]),
    ("down", ["db"], ["down", "db"]),
    ("up", ["db", "--wait-timeout", "240", "mailpit"],
     ["up", "-d", "--wait", "--wait-timeout", "240", "db", "mailpit"]),
])
def test_selective_lifecycle_delegates_to_compose(tmp_path, action, args, expected):
    project(tmp_path)
    state = tmp_path / ".odt-env/docker-odoo-runtime.json"
    state.parent.mkdir()
    state.write_text("{}")
    with patch.object(odt, "_workspace_docker_command", return_value=["docker"]), \
            patch.object(odt, "_workspace_command") as execute, \
            patch.object(odt, "sync_project") as sync, \
            patch.object(odt.subprocess, "run") as query:
        assert odt._run_lifecycle_cli("docker", action, ["--root", str(tmp_path), *args], "odoo-compose") == 0
        execute.assert_called_once_with(["docker", "compose", *expected], tmp_path.resolve())
        assert sync.call_count == int(action == "up")
        query.assert_not_called()
        assert state.exists()


def test_lifecycle_rejects_invalid_options(tmp_path):
    project(tmp_path)
    for workflow, action, args in (
        ("docker", "up", ["db", "--recreate"]),
        ("docker", "down", ["--", "--volumes"]),
        ("docker", "up", ["--wait-timeout", "0"]),
        ("venv", "start", ["--wait-timeout", "-1"]),
        ("venv", "stop", ["mailpit"]),
    ):
        with pytest.raises(SystemExit) as exc:
            odt._run_lifecycle_cli(workflow, action, ["--root", str(tmp_path), *args], "odoo-compose")
        assert exc.value.code == 2


@unittest.skipIf(os.name == "nt", "Fake POSIX docker executable; Windows generation is tested elsewhere")
class DockerLifecycle(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.project()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "docker.log"
        (self.bin / "docker").write_text("""#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$FAKE_DOCKER_LOG"
case "$*" in
  'compose ps -q odoo')
    [[ ! -f "${FAKE_DOCKER_LOG}.started" ]] || echo fake-container
    ;;
  'compose up '*) touch "${FAKE_DOCKER_LOG}.started" ;;
  'compose down') rm -f "${FAKE_DOCKER_LOG}.started" ;;
esac
""")
        (self.bin / "docker").chmod(0o755)
        self.env = dict(FAKE_DOCKER_LOG=str(self.log), PATH=str(self.bin) + os.pathsep + os.environ["PATH"])

    def command(self, name, *args):
        return ok(cli("docker", name, *args, "--root", self.ws, env=self.env))

    def test_up_rejects_name_change_before_running_docker(self):
        self.command("up")
        compose = self.ws / "compose.yaml"
        ini = self.project("[odoo]\nversion = 19.0\n[docker]\nproject_name = other\n")
        original = (ini.read_bytes(), compose.read_bytes(), self.log.read_bytes())
        fails(cli("docker", "up", "--root", self.ws, env=self.env),
              "Docker Compose project name mismatch")
        self.assertEqual((ini.read_bytes(), compose.read_bytes(), self.log.read_bytes()), original)

    def test_regeneration_selective_recreate_build_and_down(self):
        self.command("status")
        self.assertIn("compose ps -a", self.log.read_text())
        self.command("up")
        self.assertIn("compose up -d --wait", self.log.read_text())
        self.assertTrue((self.ws / "compose.yaml").exists())
        self.command("up")
        self.assertNotIn("--force-recreate", self.log.read_text())
        self.project("[odoo]\nversion = 19.0\n[config]\ndev_mode = all\n")
        self.command("setup", self.ws / "odoo-project.ini")
        self.command("up")
        self.assertIn("--no-deps --force-recreate odoo", self.log.read_text())
        self.command("up", "odoo", "--build", "--recreate", "--wait-timeout", "240")
        self.assertIn("compose up -d --wait --wait-timeout 240 --build odoo", self.log.read_text())
        self.assertIn("compose up -d --wait --wait-timeout 240 --no-deps --force-recreate odoo", self.log.read_text())
        self.assertEqual(self.log.read_text().count("--force-recreate odoo"), 2)
        self.command("down")
        self.assertIn("compose down", self.log.read_text())
        self.assertNotIn("--volumes", self.log.read_text())


def docker_source(root: Path):
    """Docker image running a Git checkout of Odoo 19 instead of the packaged Odoo."""
    ws = root / "docker-source"
    ws.mkdir()
    (ws / "odoo-project.ini").write_text("[odoo]\nversion = 19.0\n", encoding="utf-8")
    try:
        e2e_cli("docker", "setup", ws / "odoo-project.ini", "--root", ws, "--sync", "all",
            "--set", "odoo:version=19.0",
            "--set", "virtualenv:constraints=packaging<1000",
            "--set", "docker:odoo_source=workspace")
        require(ws / "odoo/.git")
        require(ws / "odoo/odoo-bin")
        constraints = ws / "docker/local/requirements/constraints.txt"
        require(constraints)
        assert "packaging<1000" in constraints.read_text()
        dockerfile = (ws / "docker/local/Dockerfile").read_text()
        assert "ENV PYTHONPATH=/opt/odoo" in dockerfile
        execute("docker", "compose", "config", "--quiet", cwd=ws)
        execute("docker", "compose", "build", "odoo", cwd=ws)
        # The Odoo image entrypoint waits for PostgreSQL even with --version.
        # --no-deps skips starting it, so make the database healthy first.
        execute("docker", "compose", "up", "-d", "--wait", "db", cwd=ws)
        execute("docker", "compose", "run", "--rm", "--no-deps", "--entrypoint", "python3", "odoo", "-c",
            "import odoo.release; assert odoo.release.__file__.startswith('/opt/odoo/'), odoo.release.__file__", cwd=ws)
        # Windows-style line endings must not break the generated Odoo launcher.
        odoo_bin = ws / "odoo/odoo-bin"
        original = odoo_bin.read_bytes()
        try:
            odoo_bin.write_bytes(original.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            execute("docker", "compose", "run", "--rm", "--no-deps", "odoo", "--version", cwd=ws)
        finally:
            odoo_bin.write_bytes(original)
        execute("docker", "compose", "run", "--rm", "odoo", "--", "-c", "/etc/odoo/odoo.conf", "-d", "odoo_workspace", "-i", "base", "--without-demo=all", "--stop-after-init", cwd=ws)
        status = execute("docker", "compose", "exec", "-T", "db", "psql", "-U", "odoo", "-d", "odoo_workspace", "-tAc", "SELECT state FROM ir_module_module WHERE name='base'", cwd=ws, capture=True).strip()
        assert status == "installed", f"Workspace Odoo did not initialize base: {status}"
    finally:
        subprocess.run(["docker", "compose", "logs", "--no-color", "--tail=80"], cwd=ws, check=False)
        subprocess.run(["docker", "compose", "down", "-v", "--remove-orphans"], cwd=ws, check=False)
    print("Docker workspace Odoo integration passed", flush=True)


@pytest.mark.integration
def test_real_docker_workspace_source(linux_docker):
    """Build and run Odoo from workspace sources."""
    run_scenario(docker_source)


@pytest.mark.parametrize("flags, expected", [
    ([], []),
    (["--build"], [["build"]]),
    (["--pull"], [["pull", "--ignore-buildable", "--policy", "always"]]),
    (["--pull", "--build"], [["pull", "--ignore-buildable", "--policy", "always"], ["build", "--pull"]]),
    (["--pull", "db"], [["pull", "--ignore-buildable", "--policy", "always", "db"]]),
    (["--pull", "mailpit", "db", "mailpit"], [["pull", "--ignore-buildable", "--policy", "always", "mailpit", "db"]]),
    (["--build", "--pull", "db"], [["pull", "--ignore-buildable", "--policy", "always", "db"], ["build"]]),
    (["--build", "--pull", "odoo"], [["build", "--pull", "odoo"], ["build", "worker"]]),
    (["--pull", "worker", "db", "--build"], [["pull", "--ignore-buildable", "--policy", "always", "db"], ["build", "--pull", "worker"], ["build", "odoo"]]),
    (["--build", "--pull", "odoo", "worker", "db"], [["pull", "--ignore-buildable", "--policy", "always", "db"], ["build", "--pull", "odoo", "worker"]]),
])
def test_setup_build_and_pull(tmp_path, flags, expected):
    ini = tmp_path / "odoo-project.ini"
    ini.write_text(DEFAULT_INI)
    commands = []

    def execute(command, *, cwd, **kwargs):
        assert cwd == tmp_path
        assert (cwd / "compose.yaml").is_file()
        commands.append(command)

    model = {"services": {"db": {"image": "postgres:16"}, "mailpit": {"image": "mailpit:1"},
                          "odoo": {"build": {"context": "."}}, "worker": {"build": {"context": "."}}}}
    with patch.object(odt, "_workspace_docker_command", return_value=["docker"]), \
            patch.object(odt, "_workspace_command", return_value=json.dumps(model).encode()) as inspect, \
            patch.object(odt, "_run_checked", side_effect=execute), \
            patch.object(odt, "require_venv") as native:
        odt._run_setup_cli("docker", [str(ini), *flags], "odoo-compose docker", flags)
    selected = []
    if "--pull" in flags:
        for name in flags[flags.index("--pull") + 1:]:
            if name.startswith("--"):
                break
            if name not in selected:
                selected.append(name)
    if selected:
        inspect.assert_called_once_with(["docker", "compose", "config", "--format", "json"], tmp_path, capture=True)
    else:
        inspect.assert_not_called()
    assert commands == [["docker", "compose", *cmd] for cmd in expected]
    record = json.loads((tmp_path / ".odt-env" / "last-provisioning.json").read_text())
    assert record["options"]["pull"] == ("--pull" in flags)
    assert record["options"]["pull_services"] == selected
    native.assert_not_called()
    assert not (tmp_path / "venv").exists()


def test_setup_pull_failure_skips_build(tmp_path):
    ini = tmp_path / "odoo-project.ini"
    ini.write_text(DEFAULT_INI)
    flags = ["--pull", "--build"]
    with patch.object(odt, "_workspace_docker_command", return_value=["docker"]), \
            patch.object(odt, "_run_checked", side_effect=RuntimeError("pull failed")) as execute:
        with pytest.raises(SystemExit) as exc:
            odt._run_setup_cli("docker", [str(ini), *flags], "odoo-compose docker", flags)
    assert exc.value.code == 1
    assert execute.call_count == 1
    assert execute.call_args.args[0] == ["docker", "compose", "pull", "--ignore-buildable", "--policy", "always"]


@pytest.mark.parametrize("flags, error", [
    (["--pull", "odoo"], "requires --build"),
    (["--pull", "db", "unknown", "--build"], "Unknown Docker Compose service 'unknown'"),
    (["--pull", "db", "odoo"], "requires --build"),
    (["--pull", "mailpit"], "Unknown Docker Compose service 'mailpit'"),
])
def test_setup_rejects_invalid_pull_selection(tmp_path, flags, error, caplog):
    ini = tmp_path / "odoo-project.ini"
    ini.write_text(DEFAULT_INI)
    model = {"services": {"db": {"image": "postgres:16", "environment": {"PASSWORD": "never-log-this-secret"}},
                          "odoo": {"build": {"context": "."}}}}
    with patch.object(odt, "_workspace_docker_command", return_value=["docker"]), \
            patch.object(odt, "_workspace_command", return_value=json.dumps(model).encode()), \
            patch.object(odt, "_run_checked") as execute:
        with pytest.raises(SystemExit) as exc:
            odt._run_setup_cli("docker", [str(ini), *flags], "odoo-compose docker", flags)
    assert exc.value.code == 1
    assert error in caplog.text
    assert "never-log-this-secret" not in caplog.text
    execute.assert_not_called()
