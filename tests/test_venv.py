"""Native workspace setup, filestore safety and real integration."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

import pytest

from odoo_devops_tools import odoo_compose as odt
from tests.common import DEFAULT_INI, WorkspaceTest, cli, fails, ok, project, run
from tests.conftest import command, windows_native_available
from tests.integration_support import (
    cli as e2e_cli, execute, expect_modules, pg, require, run_scenario, write_ini,
)


class NativeSetup(WorkspaceTest):

    def test_native_workspace_is_idempotent(self):
        self.setup_ws()
        ini = self.ws / "odoo-project.ini"
        original = ini.read_bytes()
        self.setup_ws()
        self.assertEqual(ini.read_bytes(), original)
        self.assertTrue((self.ws / "odoo-configs/odoo-server.conf").exists())
        self.assertFalse((self.ws / "compose.yaml").exists())
        self.assertFalse((self.ws / "venv").exists())
        self.assertFalse((self.ws / "odoo-scripts").exists())


class NativeFiles(WorkspaceTest):

    def test_custom_data_dir_filestore_copy_restore_and_force(self):
        self.project(DEFAULT_INI + "[config]\ndb_name = source_db\ndata_dir = custom-data\n")
        self.setup_ws("venv")
        store = self.ws / "custom-data/filestore/source_db"
        store.mkdir(parents=True)
        (store / "ci-marker").write_text("preserved", encoding="utf-8")
        archive = self.ws / "odoo-backups/store.tar.gz"
        ok(self.invoke("venv", "backup-filestore", archive))
        self.assertTrue(archive.is_file())
        self.setup_ws("venv", "--set", "config:db_name=restored_db")
        ok(self.invoke("venv", "restore-filestore", archive))
        restored = self.ws / "custom-data/filestore/restored_db/ci-marker"
        self.assertEqual(restored.read_text(encoding="utf-8"), "preserved")
        fails(self.invoke("venv", "restore-filestore", archive), "Use --force")
        restored.write_text("modified", encoding="utf-8")
        ok(self.invoke("venv", "restore-filestore", "--force", archive))
        self.assertEqual(restored.read_text(encoding="utf-8"), "preserved")
        self.assertFalse((self.ws / "odoo-data/filestore/restored_db").exists())


    def test_missing_backup_is_rejected_without_modifying_workspace(self):
        self.project()
        self.setup_ws("venv")
        fails(self.invoke("venv", "restore-db", "missing.dump"), "backup not found")
        fails(self.invoke("venv", "restore-filestore", "missing.tar.gz"), "backup not found")
        self.assertFalse((self.ws / "odoo-data/filestore").exists())


    @unittest.skipIf(os.name == "nt", "Windows PostgreSQL commands are exercised by native end-to-end job")

    def test_postgres_binary_override_rejects_invalid_binary(self):
        self.project()
        self.setup_ws("venv")
        backup = self.ws / "odoo-backups/database.dump"
        bad_bin = self.root / "postgres-bin"
        bad_bin.mkdir()
        (bad_bin / "pg_dump").mkdir()  # Deliberately a directory, not an executable.
        result = cli("venv", "backup-db", "--root", self.ws, backup, env={"POSTGRES_BIN": str(bad_bin)})
        fails(result)
        self.assertFalse(backup.exists())

def native(root: Path):
    """Real native provisioning, addons, update, DB/filestore backup and restore."""
    ini = write_ini(root / "project.ini")
    ws = root / "native"
    ws.mkdir()
    e2e_cli("venv", "setup", ini, "--root", ws, "--sync-all", "--create-venv")
    require(ws / "odoo/odoo-bin")
    require(ws / "odoo-addons/oca-web/.git")
    require(ws / "odoo-addons/oca-helpdesk/.git")
    require(ws / "odoo-configs/odoo-server.conf")
    assert not (ws / "compose.yaml").exists()
    assert json.loads((ws / ".odt-env/last-provisioning.json").read_text())["status"] == "success"

    e2e_cli("venv", "run", "-i", "web_notify,helpdesk_mgmt", "--stop-after-init", cwd=ws)
    expect_modules(lambda sql: pg("odoo", sql))
    e2e_cli("venv", "update", cwd=ws)

    original_uuid = pg("odoo", "SELECT value FROM ir_config_parameter WHERE key='database.uuid'")
    e2e_cli("venv", "setup", "--set", "system_parameters:odt.integration=first", cwd=ws)
    assert pg("odoo", "SELECT count(*) FROM ir_config_parameter WHERE key='odt.integration'") == "0"
    e2e_cli("venv", "set-system-parameters", cwd=ws)
    assert pg("odoo", "SELECT value FROM ir_config_parameter WHERE key='odt.integration'") == "first"
    e2e_cli("venv", "setup", "--set", "system_parameters:odt.integration=O'Reilly", cwd=ws)
    e2e_cli("venv", "set-system-parameters", cwd=ws)
    e2e_cli("venv", "set-system-parameters", cwd=ws)
    assert pg("odoo", "SELECT value FROM ir_config_parameter WHERE key='odt.integration'") == "O'Reilly"
    assert pg("odoo", "SELECT value FROM ir_config_parameter WHERE key='database.uuid'") == original_uuid

    # Archive backup/restore and protection against accidental overwrite.
    pg("odoo", "UPDATE ir_config_parameter SET value='source-identity' WHERE key='database.uuid'")
    pg("odoo", "UPDATE ir_config_parameter SET value='source-secret' WHERE key='database.secret'; "
       "DELETE FROM ir_config_parameter WHERE key='base.login_cooldown_duration'; "
       "INSERT INTO ir_config_parameter (key, value) VALUES "
       "('database.enterprise_code', 'source-code'), ('database.expiration_reason', 'demo'), "
       "('database.expiration_date', '2000-01-01 00:00:00') "
       "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value")
    data = ws / "odoo-data/filestore/odoo"
    data.mkdir(parents=True, exist_ok=True)
    (data / "ci-marker").write_text("filestore-ci")
    backup = ws / "odoo-backups/database.dump"
    filestore = ws / "odoo-backups/filestore.tar.gz"
    e2e_cli("venv", "backup-db", backup, cwd=ws)
    e2e_cli("venv", "backup-filestore", filestore, cwd=ws)
    require(backup)
    require(filestore)
    e2e_cli("venv", "setup", ws / "odoo-project.ini", "--root", ws, "--set", "config:db_name=odoo_restore")
    e2e_cli("venv", "restore-db", "--copy", backup, cwd=ws)
    assert pg("odoo_restore", "SELECT value FROM ir_config_parameter WHERE key='database.uuid'") != "source-identity"
    assert pg("odoo_restore", "SELECT value <> 'source-secret' FROM ir_config_parameter WHERE key='database.secret'") == "t"
    assert pg("odoo_restore", "SELECT value FROM ir_config_parameter WHERE key='base.login_cooldown_duration'") == "60"
    assert pg("odoo_restore", "SELECT value FROM ir_config_parameter WHERE key='base.login_cooldown_after'") == "10"
    assert pg("odoo_restore", "SELECT value FROM ir_config_parameter WHERE key='web.base.url'") == "http://localhost:8069"
    assert pg("odoo_restore", "SELECT count(*) FROM ir_config_parameter WHERE key='database.enterprise_code'") == "0"
    assert pg("odoo_restore", "SELECT value FROM ir_config_parameter WHERE key='database.expiration_reason'") == "demo"
    assert pg("odoo_restore", "SELECT value::timestamp = CURRENT_DATE + INTERVAL '2 month' FROM ir_config_parameter WHERE key='database.expiration_date'") == "t"
    e2e_cli("venv", "restore-db", backup, cwd=ws, expect_failure=True)
    e2e_cli("venv", "restore-db", "--force", "--move", backup, cwd=ws)
    assert pg("odoo_restore", "SELECT value FROM ir_config_parameter WHERE key='database.uuid'") == "source-identity"
    assert pg("odoo_restore", "SELECT count(*) FROM ir_config_parameter WHERE key='base.login_cooldown_duration'") == "0"
    assert pg("odoo_restore", "SELECT value FROM ir_config_parameter WHERE key='database.enterprise_code'") == "source-code"
    e2e_cli("venv", "restore-filestore", filestore, cwd=ws)
    e2e_cli("venv", "restore-filestore", filestore, cwd=ws, expect_failure=True)
    e2e_cli("venv", "restore-filestore", "--force", filestore, cwd=ws)
    assert (ws / "odoo-data/filestore/odoo_restore/ci-marker").read_text() == "filestore-ci"
    e2e_cli("venv", "neutralize", "--dry-run", cwd=ws)
    # Round-trip through the actual Restic backend on Linux.
    if shutil.which("restic"):
        restic_env = {"RESTIC_REPOSITORY": str(root / "restic"), "RESTIC_PASSWORD": "ci-test-password", "RESTIC_HOST": "odoo-compose-ci"}
        execute("restic", "init", env=restic_env)
        e2e_cli("venv", "backup-filestore-restic", cwd=ws, env=restic_env)
        e2e_cli("venv", "setup", ws / "odoo-project.ini", "--root", ws, "--set", "config:db_name=odoo_restic_restore")
        restic_env["RESTIC_SOURCE_DB_NAME"] = "odoo_restore"
        e2e_cli("venv", "restore-filestore-restic", "latest", cwd=ws, env=restic_env)
        e2e_cli("venv", "restore-filestore-restic", "latest", cwd=ws, env=restic_env, expect_failure=True)
        e2e_cli("venv", "restore-filestore-restic", "--force", "latest", cwd=ws, env=restic_env)
        assert (ws / "odoo-data/filestore/odoo_restic_restore/ci-marker").read_text() == "filestore-ci"
    print("Native integration passed", flush=True)


@pytest.mark.integration
def test_real_native_workflow(integration_stack):
    """Native virtualenv + PostgreSQL inside the test container."""
    command(*integration_stack, "run", "--rm", "-T", "--no-deps", "runner",
            "python3", "-m", "tests.test_venv")


@pytest.mark.integration
def test_real_windows_native_workflow(monkeypatch):
    """Exercise Windows virtualenv against isolated PostgreSQL in Windows CI."""
    if os.name != "nt":
        pytest.skip("Windows only")
    if not windows_native_available():
        pytest.skip("Isolated Windows PostgreSQL + uv unavailable")
    pg_dump = shutil.which("pg_dump")
    assert pg_dump, "PostgreSQL binaries must be on PATH in Windows CI"
    monkeypatch.setenv("POSTGRES_BIN", str(Path(pg_dump).parent))
    run_scenario(native)


@pytest.mark.parametrize("platform_name,folder,extension", [("nt", "Scripts", ".exe"), ("posix", "bin", "")])
def test_venv_executable_platform_paths(tmp_path, platform_name, folder, extension):
    # Use an already constructed Path; no platform-specific filesystem needed.
    expected = tmp_path / folder / ("click-odoo" + extension)
    with patch.object(odt.os, "name", platform_name):
        actual = odt._venv_executable(tmp_path, "click-odoo")
    assert actual == expected


def test_workspace_data_dir_resolution(tmp_path):
    cfg = project(tmp_path, "\n[config]\ndata_dir = data/custom\ndb_name = db\n")
    layout = odt.Layout.from_root(tmp_path)
    assert layout.venv_dir == tmp_path / "venv"
    assert layout.project_ini == tmp_path / "odoo-project.ini"
    assert layout.state_dir == tmp_path / ".odt-env"
    assert odt._workspace_filestore_path("venv", tmp_path, cfg, "db") == tmp_path.resolve() / "data/custom/filestore/db"
    assert odt._workspace_filestore_path("docker", tmp_path, cfg, "db") == "/var/lib/odoo/filestore/db"


def test_native_command_builder(tmp_path):
    cfg = project(tmp_path)
    layout = odt.Layout.from_root(tmp_path)
    layout.conf_path.parent.mkdir()
    layout.conf_path.touch()
    python = odt._venv_executable(layout.venv_dir)
    python.parent.mkdir(parents=True)
    python.touch()
    layout.odoo_dir.mkdir()
    odoo_bin = layout.odoo_dir / "odoo-bin"
    odoo_bin.touch()
    cmd = odt._build_native_odoo_command("test", tmp_path, cfg, argparse.Namespace(), ["-i", "base"])
    assert cmd == [str(python), str(odoo_bin), "-c", str(layout.conf_path),
                   "--test-enable", "--stop-after-init", "-i", "base"]


def test_native_filestore_replacement(tmp_path):
    store = tmp_path / "filestore"
    store.mkdir()
    (store / "old").touch()
    with pytest.raises(odt._WorkspaceOperationError, match="Use --force"):
        odt._check_filestore_restore("venv", tmp_path, "db", str(store), False)
    assert (store / "old").exists()
    odt._prepare_native_filestore(str(store))
    assert store.is_dir() and not list(store.iterdir())


def test_postgres_binary_directory_uses_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("POSTGRES_BIN", "tools/pgsql")
    name = "psql.exe" if odt.os.name == "nt" else "psql"
    assert odt._workspace_postgres_command("psql") == str(tmp_path.resolve() / "tools/pgsql" / name)
    monkeypatch.delenv("POSTGRES_BIN")
    assert odt._workspace_postgres_command("psql") == name


class NativeLifecycle(WorkspaceTest):
    def test_up_down_status_and_stale_pid(self):
        odoo = self.ws / "odoo"
        odoo.mkdir()
        (odoo / "odoo-bin").write_text("import time\nprint('Odoo started', flush=True)\nwhile True: time.sleep(.5)\n")
        self.project("[odoo]\nversion = 19.0\npath = odoo\n[config]\ndb_name = lifecycle_test\n")
        ok(run(sys.executable, "-m", "venv", self.ws / "venv", timeout=180))

        def invoke(*args):
            return self.invoke("venv", *args)

        state = self.ws / ".odt-env/odoo-process.json"
        self.addCleanup(lambda: cli("venv", "down", "--root", self.ws))
        self.assertIn("stopped", ok(invoke("status")))
        self.assertIn("started", ok(invoke("up")))
        first = json.loads(state.read_text())
        self.assertIn("running", ok(invoke("status")))
        self.assertIn("already running", ok(invoke("up")))
        self.project("[odoo]\nversion = 19.0\npath = odoo\n[config]\ndb_name = lifecycle_test\nlog_level = debug\n")
        self.assertIn("started", ok(invoke("up")))
        second = json.loads(state.read_text())
        self.assertNotEqual(first["identity"], second["identity"])
        self.assertIn("stopped", ok(invoke("down")))
        self.assertIn("already stopped", ok(invoke("down")))
        state.write_text(json.dumps(dict(pid=os.getpid(), root=str(self.ws), identity="wrong")))
        self.assertIn("stale", ok(invoke("status")))
        self.assertIn("already stopped", ok(invoke("down")))


if __name__ == "__main__":
    run_scenario(native)
