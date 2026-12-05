"""Direct regression tests for the extracted, independently testable helpers."""

import argparse
import configparser
import re
import stat
import sys
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from unittest.mock import patch

import pytest

from odoo_devops_tools import odoo_compose as odt


def project(tmp_path, extra=""):
    ini = tmp_path / "odoo-project.ini"
    ini.write_text("[odoo]\nversion = 19.0\n" + extra, encoding="utf-8")
    return odt.load_project_config(ini, log_resolved=False)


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
def test_lifecycle_selects_positional_workspace(tmp_path, monkeypatch, workflow):
    root = tmp_path / "workspace"
    root.mkdir()
    project(root)
    monkeypatch.chdir(tmp_path)
    with patch.object(odt, f"_run_{'native' if workflow == 'venv' else 'docker'}_lifecycle", return_value=0) as run:
        for action in ("up", "down", "status"):
            assert odt._run_lifecycle_cli(workflow, action, ["workspace"], "odoo-compose") == 0
            assert run.call_args.args[:3] == (action, root.resolve(), root.resolve() / "odoo-project.ini")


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


@pytest.mark.parametrize("shallow,commit", [(True, None), (False, None), (False, "abc123")])
@pytest.mark.parametrize("spec_type", [odt.OdooSpec, odt.AddonSpec])
def test_sync_git_source_keeps_checkout_policy(tmp_path, shallow, commit, spec_type):
    kwargs = dict(repo="example", branch="19.0", shallow=shallow, commit=commit)
    if spec_type is odt.OdooSpec:
        kwargs["version"] = "19.0"
    spec = spec_type(**kwargs)
    with patch.object(odt, "ensure_repo") as ensure, \
            patch.object(odt, "checkout_branch") as branch, \
            patch.object(odt, "checkout_commit") as checkout:
        odt._sync_git_source(tmp_path, spec)
    short = bool(commit or shallow)
    depth = 1 if short else None
    ensure.assert_called_once_with("example", tmp_path, branch="19.0", depth=depth,
                                   single_branch=short, fetch_all=not short)
    if commit:
        checkout.assert_called_once_with(tmp_path, commit, branch="19.0", fetch_all=False, depth=1)
        branch.assert_not_called()
    else:
        expected = dict(fetch_all=not short, depth=depth)
        if shallow:
            expected["already_fetched"] = True
        branch.assert_called_once_with(tmp_path, "19.0", **expected)
        checkout.assert_not_called()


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


def test_filestore_guard_keeps_docker_user_distinction(tmp_path):
    with patch.object(odt, "_workspace_docker_command", return_value=["docker"]), \
            patch.object(odt, "_workspace_command", return_value=b"exists") as run:
        with pytest.raises(odt._WorkspaceOperationError, match="Use --force"):
            odt._check_filestore_restore("docker", tmp_path, "db", "/path", False)
        assert "--user" not in run.call_args.args[0]
        odt._check_filestore_restore("docker", tmp_path, "db", "/path", True, user_args=("--user", "0:0"))
        cmd = run.call_args.args[0]
        assert cmd[cmd.index("--user") + 1] == "0:0"


def test_native_filestore_replacement(tmp_path):
    store = tmp_path / "filestore"
    store.mkdir()
    (store / "old").touch()
    with pytest.raises(odt._WorkspaceOperationError, match="Use --force"):
        odt._check_filestore_restore("venv", tmp_path, "db", str(store), False)
    assert (store / "old").exists()
    odt._prepare_native_filestore(str(store))
    assert store.is_dir() and not list(store.iterdir())


@pytest.mark.parametrize("name", ["../escape", "/odoo/file", "odoo/../escape", "odoo\\file", "other/file"])
def test_bundle_rejects_unsafe_paths(name):
    with pytest.raises(Exception, match="(Unsafe|Unsupported)"):
        odt._validate_bundle_member(zipfile.ZipInfo(name))


def test_bundle_rejects_normalized_backslash_path():
    info = zipfile.ZipInfo("odoo\\file")
    # Simulate Windows normalization even when running on Linux.
    info.filename = "odoo/file"
    with pytest.raises(Exception, match="Unsafe"):
        odt._validate_bundle_member(info)


def test_bundle_member_and_checksum(tmp_path):
    assert odt._validate_bundle_member(zipfile.ZipInfo("odoo/requirements.txt")) == PurePosixPath("odoo/requirements.txt")
    link = zipfile.ZipInfo("odoo/link")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(Exception, match="Symbolic links"):
        odt._validate_bundle_member(link)
    for name in ("odoo", "odoo-addons", "wheelhouse"):
        (tmp_path / name).mkdir()
    (tmp_path / "odoo-project.ini").write_text("[odoo]\nversion = 19.0\n", encoding="utf-8")
    lock = tmp_path / "wheelhouse" / "all-requirements.lock.txt"
    lock.write_bytes(b"package==1\n")
    manifest = {"files": odt._bundle_file_manifest(tmp_path)}
    odt._verify_extracted_bundle(tmp_path, manifest)
    lock.write_bytes(b"package==2\n")
    with pytest.raises(Exception, match="checksum failed"):
        odt._verify_extracted_bundle(tmp_path, manifest)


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


@pytest.mark.parametrize("target", ["docker", "venv"])
def test_cli_backup_restore_and_preview_paths_use_cwd(tmp_path, target, monkeypatch):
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
    (root / "neutralize").mkdir()
    (root / "neutralize/01.sql").write_text("SELECT 1;", encoding="utf-8")
    assert odt._run_neutralize_cli(target, args + ["--dry-run", "preview"], "odoo-compose") == 0
    assert (tmp_path / "preview/01.sql").is_file()
    assert not (root / "preview").exists()
    assert odt._run_neutralize_cli(target, args + ["--dry-run"], "odoo-compose") == 0
    assert (root / ".odt-env/neutralize-preview/01.sql").is_file()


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


def test_postgres_binary_directory_uses_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("POSTGRES_BIN", "tools/pgsql")
    name = "psql.exe" if odt.os.name == "nt" else "psql"
    assert odt._workspace_postgres_command("psql") == str(tmp_path.resolve() / "tools/pgsql" / name)
    monkeypatch.delenv("POSTGRES_BIN")
    assert odt._workspace_postgres_command("psql") == name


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
