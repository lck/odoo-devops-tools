"""Shared database restore, neutralization and system parameter tests."""

import re
import uuid
from unittest.mock import patch

import pytest

from odoo_devops_tools import odoo_compose as odt
from tests.common import project


@pytest.mark.parametrize("target", ["docker", "venv"])
def test_neutralize_multiple_directories(tmp_path, target, caplog):
    root = tmp_path / "workspace"
    root.mkdir()
    common = tmp_path / "common scripts"
    common.mkdir()
    testing = tmp_path / "testing"
    testing.mkdir()
    # The first directory sorts after the second by filename; repeated names
    # must not overwrite one another in the preview.
    (common / "02-last.sql").write_text("SELECT 2;", encoding="utf-8")
    (common / "01-first.sql").write_text("SELECT ${vars:value};", encoding="utf-8")
    (testing / "01-first.sql").write_text("SELECT 3;", encoding="utf-8")
    (common / "nested").mkdir()
    (common / "nested/ignored.sql").write_text("SELECT 4;", encoding="utf-8")
    (common / "ignored.txt").write_text("ignored", encoding="utf-8")
    (common / "ignored.sql").mkdir()
    project(root, f"[config]\ndb_name = demo\n[vars]\nvalue = hello\n"
                  f"[neutralize]\npaths =\n    ../common scripts\n    {testing}\n")
    args = [str(root)]
    expected = ["SELECT E'hello';", "SELECT 2;", "SELECT 3;"]
    with caplog.at_level("INFO"), patch.object(odt.subprocess, "run") as run:
        assert odt._run_neutralize_cli(target, args + ["--dry-run"], "odoo-compose") == 0
        run.assert_not_called()
    preview = root / ".odt-env/neutralize-preview"
    files = sorted(preview.iterdir())
    assert [p.name for p in files] == ["0001-01-first.sql", "0002-02-last.sql", "0003-01-first.sql"]
    assert [p.read_text(encoding="utf-8") for p in files] == expected
    assert caplog.text.index(str(common.resolve())) < caplog.text.index(str(testing.resolve()))
    assert (common / "01-first.sql").read_text(encoding="utf-8") == "SELECT ${vars:value};"

    layout = odt.Layout.from_root(root)
    for path in (odt._venv_executable(layout.venv_dir), layout.odoo_dir / "odoo-bin", layout.conf_path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    with patch.object(odt.subprocess, "run") as run, patch.object(odt, "_run_neutralize_command") as execute:
        run.return_value.returncode = 0
        run.return_value.stdout = b"demo\n"
        assert odt._run_neutralize_cli(target, args, "odoo-compose") == 0
        run.assert_called_once()
        assert "neutralize" in execute.call_args_list[0].args[0]
        assert [call.kwargs["input_sql"] for call in execute.call_args_list[1:]] == expected


@pytest.mark.parametrize("target", ["docker", "venv"])
@pytest.mark.parametrize("setting,expected", [
    ("", ["default.sql"]), ("[neutralize]\n", ["default.sql"]),
    ("[neutralize]\npaths =\n", []),
    ("[neutralize]\npaths = custom\n", ["custom.sql"]),
])
def test_neutralize_default_empty_and_single_path(tmp_path, target, setting, expected):
    project(tmp_path, "[config]\ndb_name = demo\n" + setting)
    for dirname, filename in (("neutralize", "default.sql"), ("custom", "custom.sql")):
        directory = tmp_path / dirname
        directory.mkdir()
        (directory / filename).write_text("SELECT 1;", encoding="utf-8")
    with patch.object(odt.subprocess, "run") as run:
        assert odt._run_neutralize_cli(target, ["--root", str(tmp_path), "--dry-run"], "odoo-compose") == 0
        run.assert_not_called()
    assert sorted(p.name for p in (tmp_path / ".odt-env/neutralize-preview").iterdir()) == expected


@pytest.mark.parametrize("target", ["docker", "venv"])
@pytest.mark.parametrize("invalid", ["missing", "file", "bad_sql"])
def test_neutralize_validates_all_sources_before_database_or_preview(tmp_path, target, invalid, caplog):
    project(tmp_path, f"[config]\ndb_name = demo\n[neutralize]\npaths =\n    valid\n    {invalid}\n")
    (tmp_path / "valid").mkdir()
    (tmp_path / "valid/01.sql").write_text("SELECT 1;", encoding="utf-8")
    (tmp_path / "file").touch()
    (tmp_path / "bad_sql").mkdir()
    (tmp_path / "bad_sql/02.sql").write_text("SELECT ${vars:missing};", encoding="utf-8")
    args = ["--root", str(tmp_path)]
    with patch.object(odt.subprocess, "run") as run, patch.object(odt, "_run_neutralize_command") as execute:
        assert odt._run_neutralize_cli(target, args, "odoo-compose") == 1
        assert odt._run_neutralize_cli(target, args + ["--dry-run"], "odoo-compose") == 1
        run.assert_not_called()
        execute.assert_not_called()
    assert not (tmp_path / ".odt-env/neutralize-preview").exists()
    assert ("missing interpolation reference" if invalid == "bad_sql" else "is not a directory") in caplog.text


def test_neutralize_preview_cannot_write_into_source_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    project(tmp_path, "[neutralize]\npaths =\n    common\n    testing\n")
    for name in ("common", "testing"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "01.sql").write_text("SELECT 1;", encoding="utf-8")
    assert odt._run_neutralize_cli("docker", ["--root", str(tmp_path), "--dry-run", "testing"], "odoo-compose") == 1
    assert [p.name for p in (tmp_path / "testing").iterdir()] == ["01.sql"]


@pytest.mark.parametrize("target,port", [("docker", 8069), ("venv", 8070)])
@pytest.mark.parametrize("mode", [[], ["--copy"], ["--move"]])
def test_restore_database_uses_only_postgres(tmp_path, target, port, mode):
    project(tmp_path, "[config]\ndb_name = demo\nhttp_port = 8070\n")
    dump = tmp_path / "backup.dump"
    dump.write_bytes(b"mock dump")
    args = ["-r", str(tmp_path), *mode, str(dump)]
    with patch.object(odt.subprocess, "run") as run:
        run.return_value.returncode = 0
        run.return_value.stdout = b""
        assert odt._run_backup_restore_cli(target, "restore-db", args, "odoo-compose") == 0
    calls = run.call_args_list
    commands = [call.args[0] for call in calls]
    assert len(commands) == (3 if mode == ["--move"] else 4)
    assert "SELECT datname FROM pg_database" in commands[0]
    assert any("createdb" in arg for arg in commands[1])
    assert any("pg_restore" in arg for arg in commands[2])
    if target == "docker":
        assert all("exec" in cmd and "db" in cmd for cmd in commands)
    assert not (tmp_path / "venv").exists()
    assert not (tmp_path / "odoo-configs").exists()
    assert not any("click-odoo" in arg for cmd in commands for arg in cmd)
    if mode == ["--move"]:
        assert all("input" not in call.kwargs for call in calls)
        return
    assert any("psql" in arg for arg in commands[3])
    assert "ON_ERROR_STOP=1" in commands[3]
    sql = calls[3].kwargs["input"].decode()
    assert sql.startswith("BEGIN;\n") and sql.endswith("COMMIT;\n")
    assert "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value" in sql
    assert uuid.UUID(re.search(r"'database.secret', '([^']+)'", sql)[1]).version == 4
    assert uuid.UUID(re.search(r"'database.uuid', '([^']+)'", sql)[1]).version == 1
    assert re.search(r"'database.create_date', '\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}'", sql)
    assert f"('web.base.url', 'http://localhost:{port}')" in sql
    assert "('base.login_cooldown_after', '10')" in sql
    assert "('base.login_cooldown_duration', '60')" in sql
    assert "DELETE FROM ir_config_parameter WHERE key = 'database.enterprise_code'" in sql
    assert "key = 'database.expiration_reason' AND value != 'demo'" in sql
    assert "CURRENT_DATE + INTERVAL '2 month'" in sql
    assert calls[3].kwargs["stderr"] == odt.subprocess.DEVNULL


@pytest.mark.parametrize("target", ["docker", "venv"])
@pytest.mark.parametrize("failed_step", ["pg_restore", "reset"])
def test_restore_database_stops_on_error(tmp_path, target, failed_step, caplog):
    project(tmp_path, "[config]\ndb_name = demo\n")
    dump = tmp_path / "backup.dump"
    dump.touch()

    def execute(command, **kwargs):
        failed = ("input" in kwargs if failed_step == "reset" else
                  any("pg_restore" in arg for arg in command))
        return odt.subprocess.CompletedProcess(command, 1 if failed else 0, stdout=b"")

    with patch.object(odt.subprocess, "run", side_effect=execute) as run:
        assert odt._run_backup_restore_cli(target, "restore-db", ["-r", str(tmp_path), str(dump)], "odoo-compose") == 1
    assert run.call_count == (4 if failed_step == "reset" else 3)
    if failed_step == "reset":
        assert "database restored, but database identity SQL reset failed" in caplog.text


@pytest.mark.parametrize("workflow", ["docker", "venv"])
def test_set_system_parameters_sql_and_workspace(tmp_path, monkeypatch, caplog, workflow):
    root = tmp_path / "workspace"
    root.mkdir()
    project(root, "[config]\ndb_name = demo\ndb_host = localhost\ndb_port = 5433\n"
                  "db_user = testuser\ndb_password = private-db-password\n"
                  "[vars]\nurl = https://example.test\n"
                  "[system_parameters]\nweb.base.url = ${vars:url}\n"
                  "custom.setting = O'Reilly \\ path; DROP TABLE example; --\n"
                  "custom.empty =\ncustom.flag = False\ncustom.multiline = first\n    second\n"
                  "custom.unicode = žluťoučký kôň\n")
    monkeypatch.chdir(tmp_path)
    caplog.set_level("INFO")
    with patch.object(odt.subprocess, "run") as execute:
        execute.return_value.returncode = 0
        assert odt._run_set_system_parameters_cli(workflow, ["-r", "workspace"], "odoo-compose") == 0
        execute.assert_called_once()
        command = execute.call_args.args[0]
        kwargs = execute.call_args.kwargs
        sql = kwargs["input"].decode("utf-8")
        assert command[-6:] == ["-X", "-w", "-v", "ON_ERROR_STOP=1", "-d", "demo"]
        assert kwargs["cwd"] == root.resolve()
        assert kwargs["stdout"] == kwargs["stderr"] == odt.subprocess.DEVNULL
        assert sql.startswith("BEGIN;\nSET client_encoding = 'UTF8';\n") and sql.endswith("COMMIT;\n")
        assert "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value" in sql
        for key, value in (("web.base.url", "https://example.test"),
                           ("custom.setting", "O'Reilly \\ path; DROP TABLE example; --"),
                           ("custom.empty", ""), ("custom.flag", "False"),
                           ("custom.multiline", "first\nsecond"),
                           ("custom.unicode", "žluťoučký kôň")):
            assert f"({odt._neutralize_sql_literal(key)}, {odt._neutralize_sql_literal(value)})" in sql
        assert "O''Reilly" in sql and "private-db-password" not in sql
        assert "O'Reilly" not in " ".join(command) + caplog.text
        if workflow == "docker":
            assert command[-12:-6] == ["exec", "-T", "db", "psql", "-U", "odoo"]
            assert kwargs["env"] is None
        else:
            assert kwargs["env"]["PGPASSWORD"] == "private-db-password"
            assert kwargs["env"]["PGPORT"] == "5433"
        execute.return_value.returncode = 3
        assert odt._run_set_system_parameters_cli(workflow, ["workspace/odoo-project.ini"], "odoo-compose") == 1
        assert "O'Reilly" not in caplog.text


@pytest.mark.parametrize("extra", ["", "[system_parameters]\n", "[system_parameters]\na = ${vars:missing}\n", "[system_parameters]\na = bad\x00value\n"])
def test_system_parameters_no_database_on_empty_or_invalid_ini(tmp_path, extra):
    project(tmp_path, extra)
    with patch.object(odt.subprocess, "run") as execute:
        result = odt._run_set_system_parameters_cli("docker", [str(tmp_path)], "odoo-compose")
        assert result == (1 if "a =" in extra else 0)
        execute.assert_not_called()
