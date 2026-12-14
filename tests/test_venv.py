"""Native workspace setup, filestore safety and real integration."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import socket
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
    e2e_cli("venv", "setup", ini, "--root", ws, "--sync", "all", "--build")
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
    e2e_cli("venv", "neutralize", cwd=ws)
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
    def test_start_stop_status_and_stale_pid(self):
        odoo = self.ws / "odoo"
        odoo.mkdir()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        (odoo / "odoo-bin").write_text(f"""import time
from http.server import BaseHTTPRequestHandler, HTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'Odoo ready')
time.sleep(.6)
HTTPServer(('127.0.0.1', {port}), Handler).serve_forever()
""")
        ini = f"[odoo]\nversion = 19.0\npath = odoo\n[config]\ndb_name = lifecycle_test\nhttp_port = {port}\n"
        self.project(ini)
        ok(run(sys.executable, "-m", "venv", self.ws / "venv", timeout=180))

        def invoke(*args):
            return self.invoke("venv", *args)

        state = self.ws / ".odt-env/odoo-process.json"
        self.addCleanup(lambda: cli("venv", "stop", "--root", self.ws))
        self.assertIn("stopped", ok(invoke("status")))
        output = ok(invoke("start", "odoo", "--wait-timeout", "20"))
        self.assertIn("started", output)
        self.assertIn("HTTP ready", output)
        first = json.loads(state.read_text())
        self.assertIn("running", ok(invoke("status")))
        output = ok(invoke("start", "odoo", "--wait-timeout", "20"))
        self.assertIn("already running", output)
        self.assertIn("HTTP ready", output)
        self.project(ini + "log_level = debug\n")
        self.assertIn("HTTP ready", ok(invoke("start", "odoo", "--wait-timeout", "20")))
        second = json.loads(state.read_text())
        self.assertNotEqual(first["identity"], second["identity"])
        self.assertIn("stopped", ok(invoke("stop", "odoo")))
        self.assertIn("already stopped", ok(invoke("stop", "odoo")))
        state.write_text(json.dumps(dict(pid=os.getpid(), root=str(self.ws), identity="wrong")))
        self.assertIn("stale", ok(invoke("status")))
        self.assertIn("already stopped", ok(invoke("stop", "odoo")))


@pytest.mark.parametrize("status, running, message", [(200, True, None), (303, True, None), (404, True, "timed out"), (503, True, "timed out"), (200, False, "exited")])
def test_native_wait_ready(tmp_path, status, running, message):
    from unittest.mock import Mock
    connection = Mock()
    connection.getresponse.return_value.status = status
    with patch.object(odt, "_native_process_running", return_value=running), \
            patch.object(odt.http.client, "HTTPConnection", return_value=connection) as http, \
            patch.object(odt.time, "monotonic", side_effect=[0, 0, 1, 1]), \
            patch.object(odt.time, "sleep"):
        if message:
            with pytest.raises(odt._WorkspaceOperationError, match=message):
                odt._native_wait_ready(tmp_path, {}, {"http_interface": "0.0.0.0", "http_port": "8070"}, 1)
        else:
            odt._native_wait_ready(tmp_path, {}, {"http_interface": "0.0.0.0", "http_port": "8070"}, 1)
            http.assert_called_once_with("127.0.0.1", 8070, timeout=1)
            connection.request.assert_called_once_with("GET", "/web/login")
        if running:
            connection.close.assert_called_once()


if __name__ == "__main__":
    run_scenario(native)


@pytest.mark.parametrize("values, expected", [
    (None, None),
    ([], {"mailpit": odt._DEFAULT_MAILPIT_VERSION.lstrip("v"), "restic": odt._DEFAULT_RESTIC_VERSION}),
    (["restic"], {"restic": odt._DEFAULT_RESTIC_VERSION}),
    (["mailpit=latest", "restic=v0.19.0"], {"mailpit": "latest", "restic": "0.19.0"}),
])
def test_install_tools_selection(values, expected):
    assert odt._parse_install_tools(values) == expected


@pytest.mark.parametrize("values", [["unknown"], ["restic="], ["mailpit=../bad"], ["restic", "restic=latest"]])
def test_install_tools_invalid_selection(values):
    with pytest.raises(ValueError):
        odt._parse_install_tools(values)


def test_install_tools_setup_cli(tmp_path):
    project(tmp_path, "[config]\ndb_name = demo\n")
    ini = tmp_path / "odoo-project.ini"
    args = [str(ini), "--root", str(tmp_path), "--install-tools", "restic=latest"]
    with patch.object(odt, "_install_native_tools") as install:
        odt._run_setup_cli("venv", args, "odoo-compose venv", args)
        assert install.call_args.args[0].root == tmp_path.resolve()
        assert install.call_args.args[1] == {"restic": "latest"}
        record = json.loads(odt._provisioning_paths(odt.Layout.from_root(tmp_path), "test")[3].read_text())
        assert record["options"]["install_tools"] == {"restic": "latest"}
    fails(cli("docker", "setup", ini, "--install-tools"), "unrecognized arguments")
    fails(cli("venv", "setup", ini, "--install-tools", "unknown"), "Unknown tool")


@pytest.mark.parametrize("name,system,arch,asset", [
    ("restic", "linux", "amd64", "restic_0.19.1_linux_amd64.bz2"),
    ("restic", "windows", "amd64", "restic_0.19.1_windows_amd64.zip"),
    ("mailpit", "darwin", "arm64", "mailpit-darwin-arm64.tar.gz"),
    ("mailpit", "windows", "arm64", "mailpit-windows-arm64.zip"),
])
def test_tool_asset_names(name, system, arch, asset):
    assert odt._tool_asset_name(name, "0.19.1", system, arch) == asset


@pytest.mark.parametrize("name,system", [("restic", "linux"), ("restic", "windows"),
                                          ("mailpit", "linux"), ("mailpit", "windows")])
@pytest.mark.parametrize("bad_checksum", [False, True])
def test_install_tool_download(tmp_path, monkeypatch, caplog, name, system, bad_checksum):
    import bz2
    import hashlib
    import io
    import tarfile
    import zipfile

    layout = odt.Layout.from_root(tmp_path)
    layout.bin_dir.mkdir()
    suffix = ".exe" if system == "windows" else ""
    destination = layout.bin_dir / (name + suffix)
    destination.write_bytes(b"old")
    version = "0.19.1"
    asset = odt._tool_asset_name(name, version, system, "amd64")
    member = asset.removesuffix(".zip") + ".exe" if name == "restic" and system == "windows" else destination.name
    if asset.endswith(".bz2"):
        data = bz2.compress(b"new")
    else:
        buffer = io.BytesIO()
        if asset.endswith(".zip"):
            with zipfile.ZipFile(buffer, "w") as archive:
                archive.writestr(member, b"new")
                archive.writestr("../../unrelated", b"ignored")
        else:
            with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
                info = tarfile.TarInfo(member)
                info.size = 3
                archive.addfile(info, io.BytesIO(b"new"))
        data = buffer.getvalue()
    digest = "0" * 64 if bad_checksum else hashlib.sha256(data).hexdigest()
    release = {"tag_name": "v" + version, "assets": [{"name": asset, "digest": "sha256:" + digest}]}
    monkeypatch.setattr(odt, "_native_tool_platform", lambda: (system, "amd64"))
    monkeypatch.setattr(odt, "_native_tool_executable", lambda *_: destination)
    def version_command(command, **kwargs):
        executable = Path(command[0])
        expected_args = ["version", "--no-release-check"] if name == "mailpit" else ["version"]
        assert command[1:] == expected_args
        installed = version if executable.read_bytes() == b"new" else "0.18.0"
        prefix = str(executable) if name == "mailpit" else name
        return odt.subprocess.CompletedProcess(command, 0, f"{prefix} v{installed} compiled with go1.26", "")
    monkeypatch.setattr(odt.subprocess, "run", version_command)
    urls = []
    def request(url):
        urls.append(url)
        return io.BytesIO(json.dumps(release).encode() if "api.github.com" in url else data)
    monkeypatch.setattr(odt, "_tool_request", request)
    with caplog.at_level("INFO", logger="odoo-compose"):
        if bad_checksum:
            with pytest.raises(ValueError, match="SHA-256 mismatch"):
                odt._install_native_tools(layout, {name: "latest"})
            assert destination.read_bytes() == b"old"
        else:
            odt._install_native_tools(layout, {name: "latest"})
            assert destination.read_bytes() == b"new"
            assert "Verified SHA-256" in caplog.text
            assert f"Installed {name} {version}" in caplog.text
            odt._install_native_tools(layout, {name: version})
            assert "already installed; skipping" in caplog.text
    assert urls[0].endswith("/releases/latest")
    assert urls[1].endswith("/v" + version + "/" + asset)
    assert len(urls) == 2
    assert list(layout.bin_dir.iterdir()) == [destination]


def test_local_restic_precedence(tmp_path, monkeypatch):
    local = odt._native_tool_executable(tmp_path, "restic")
    local.parent.mkdir()
    local.touch()
    env = {"RESTIC_REPOSITORY": "repo"}
    assert odt._workspace_restic_command("venv", ["snapshots"], env, tmp_path)[0] == str(local.resolve())
    custom = tmp_path / "custom-restic"
    assert odt._workspace_restic_command("venv", [], {**env, "RESTIC_BIN": str(custom)}, tmp_path)[0] == str(custom.resolve())
    local.unlink()
    monkeypatch.setattr(odt.shutil, "which", lambda _: str(custom))
    assert odt._workspace_restic_command("venv", [], env, tmp_path)[0] == str(custom.resolve())


@pytest.mark.parametrize("source", ["local", "override", "path", "missing"])
def test_restic_logs_executable_before_repository_validation(tmp_path, monkeypatch, caplog, source):
    project(tmp_path, "[config]\ndb_name = demo\n")
    monkeypatch.delenv("RESTIC_REPOSITORY", raising=False)
    monkeypatch.delenv("RESTIC_BIN", raising=False)
    local = odt._native_tool_executable(tmp_path, "restic")
    custom = tmp_path / "custom-restic"
    if source in ("local", "override"):
        local.parent.mkdir()
        local.touch()
    if source == "override":
        monkeypatch.setenv("RESTIC_BIN", str(custom))
    monkeypatch.setattr(odt.shutil, "which", lambda _: str(custom) if source == "path" else None)
    expected = (str(local.resolve()) if source == "local" else
                "restic (not found in PATH)" if source == "missing" else str(custom.resolve()))
    with caplog.at_level("INFO"), patch.object(odt, "_workspace_command") as run:
        assert odt._run_backup_restore_cli("venv", "restic", ["-r", str(tmp_path), "version"], "odoo-compose") == 1
    run.assert_not_called()
    assert f"Restic executable: {expected}" in caplog.messages
    assert caplog.messages.index(f"Restic executable: {expected}") < caplog.messages.index("RESTIC_REPOSITORY is not set")


@pytest.mark.parametrize("name,output,expected", [
    ("restic", "restic 0.19.1 compiled with go1.26 on linux/amd64", "0.19.1"),
    ("mailpit", "mailpit v1.31.3 compiled with go1.26 on linux/amd64", "1.31.3"),
    ("mailpit", "mailpit v1.31.30 compiled with go1.26", "1.31.30"),
    ("mailpit", "{executable} v1.35.0 compiled with go1.26 on linux/amd64", "1.35.0"),
    ("mailpit.exe", "{executable} v1.35.0 compiled with go1.26 on windows/amd64", "1.35.0"),
    ("mailpit", "{executable} dev compiled with go1.26", None),
    ("restic", "unexpected output", None),
])
def test_native_tool_version(tmp_path, name, output, expected):
    from subprocess import CompletedProcess
    directory = tmp_path / "path with spaces"
    directory.mkdir()
    executable = directory / name
    executable.touch()
    tool = name.removesuffix(".exe")
    with patch.object(odt.subprocess, "run", return_value=CompletedProcess([], 0, output.format(executable=executable), "")) as run:
        assert odt._native_tool_version(tool, executable) == expected
        assert run.call_args.args[0] == [str(executable), "version"] + (["--no-release-check"] if tool == "mailpit" else [])


def test_native_tool_version_failed_command(tmp_path, caplog):
    from subprocess import CompletedProcess
    executable = tmp_path / "mailpit"
    executable.touch()
    with caplog.at_level("INFO", logger="odoo-compose"):
        with patch.object(odt.subprocess, "run", return_value=CompletedProcess([], 1, "mailpit v1.35.0", "command failed")):
            assert odt._native_tool_version("mailpit", executable) is None
    assert "command failed" in caplog.text
    assert "exit 1" in caplog.text


def test_install_restic_with_checksum_file(tmp_path, monkeypatch):
    import bz2
    import hashlib
    import io

    layout = odt.Layout.from_root(tmp_path)
    destination = layout.bin_dir / "restic"
    monkeypatch.setattr(odt, "_native_tool_platform", lambda: ("linux", "amd64"))
    monkeypatch.setattr(odt, "_native_tool_executable", lambda *_: destination)
    monkeypatch.setattr(odt, "_native_tool_version", lambda name, path: "0.18.0" if path.is_file() else None)
    asset = "restic_0.18.0_linux_amd64.bz2"
    data = bz2.compress(b"binary")
    sums = f"{hashlib.sha256(data).hexdigest()}  {asset}\n".encode()
    release = {"tag_name": "v0.18.0", "assets": [{"name": asset}, {"name": "SHA256SUMS"}]}
    urls = []
    def request(url):
        urls.append(url)
        return io.BytesIO(json.dumps(release).encode() if "api.github.com" in url else sums if url.endswith("SHA256SUMS") else data)
    monkeypatch.setattr(odt, "_tool_request", request)
    odt._install_native_tools(layout, {"restic": "0.18.0"})
    assert urls[0].endswith("/releases/tags/v0.18.0")
    assert urls[1].endswith("/SHA256SUMS")
    assert destination.read_bytes() == b"binary"


def test_install_tool_rejects_unverified_release(tmp_path, monkeypatch):
    layout = odt.Layout.from_root(tmp_path)
    monkeypatch.setattr(odt, "_native_tool_platform", lambda: ("linux", "amd64"))
    monkeypatch.setattr(odt, "_tool_release", lambda *_: {"tag_name": "v1.31.3", "assets": [{"name": "mailpit-linux-amd64.tar.gz"}]})
    with patch.object(odt, "_tool_download") as download:
        with pytest.raises(ValueError, match="No SHA-256 checksum"):
            odt._install_native_tools(layout, {"mailpit": "1.31.3"})
        download.assert_not_called()
    assert not list(layout.bin_dir.iterdir())


@pytest.mark.parametrize("flags, reuse, bundle, clear_cache, fail_install", [
    (["--build"], False, False, False, False),
    (["--build", "--reuse-wheelhouse"], True, False, False, False),
    (["--build-bundle"], False, True, False, False),
    (["--build-bundle", "--reuse-wheelhouse"], True, True, False, False),
    (["--build", "--build-bundle", "--clear-pip-cache"], False, True, True, False),
    (["--build", "--build-bundle", "--reuse-wheelhouse"], True, True, False, False),
    (["--build-bundle"], False, True, False, True),
])
def test_setup_build_and_bundle(tmp_path, flags, reuse, bundle, clear_cache, fail_install):
    ini = tmp_path / "odoo-project.ini"
    ini.write_text(DEFAULT_INI)
    layout = odt.Layout.from_root(tmp_path)
    layout.odoo_dir.mkdir()
    (layout.odoo_dir / "requirements.txt").write_text("example==1\n")
    layout.venv_dir.mkdir()
    old_venv = layout.venv_dir / "old"
    old_venv.touch()
    layout.wheelhouse_dir.mkdir()
    old_wheel = layout.wheelhouse_dir / "existing.whl"
    old_wheel.touch()
    lock = layout.wheelhouse_dir / "all-requirements.lock.txt"
    lock.write_text("example==1\n")
    events = []

    def create_venv(**kwargs):
        assert not old_venv.exists()
        assert kwargs["reuse_wheelhouse"] == reuse
        executable = odt._venv_executable(layout.venv_dir, "python")
        executable.parent.mkdir(parents=True)
        executable.touch()
        events.append("venv")

    def compile_lock(**kwargs):
        kwargs["output_lock_path"].write_text("example==1\n")
        events.append("lock")

    def wheelhouse(**kwargs):
        assert kwargs["clear_pip_cache"] == clear_cache
        assert not old_wheel.exists()
        (layout.wheelhouse_dir / "new.whl").touch()
        events.append("wheelhouse")

    def install(**kwargs):
        assert kwargs["requirements_path"] == lock
        events.append("install")
        if fail_install:
            raise RuntimeError("installation failed")

    def editable(cmd, **kwargs):
        assert "-e" in cmd and str(layout.odoo_dir) in cmd
        events.append("editable")

    def package(**kwargs):
        events.append("bundle")
        return kwargs["output_path"]

    with patch.object(odt, "require_venv", side_effect=create_venv), \
            patch.object(odt, "compile_all_requirements_lock", side_effect=compile_lock), \
            patch.object(odt, "build_wheelhouse_from_requirements", side_effect=wheelhouse), \
            patch.object(odt, "pip_install_requirements_file", side_effect=install), \
            patch.object(odt, "_run_checked", side_effect=editable), \
            patch.object(odt, "create_workspace_bundle", side_effect=package):
        args = [str(ini), "--no-provisioning-log", *flags]
        if fail_install:
            with pytest.raises(SystemExit) as exc:
                odt._run_setup_cli("venv", args, "odoo-compose venv", flags)
            assert exc.value.code == 1
        else:
            odt._run_setup_cli("venv", args, "odoo-compose venv", flags)
    expected = ["venv"] + ([] if reuse else ["lock", "wheelhouse"]) + ["install"]
    if not fail_install:
        expected += ["editable"] + (["bundle"] if bundle else [])
    assert events == expected
    assert old_wheel.exists() == reuse
