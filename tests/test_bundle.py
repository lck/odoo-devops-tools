"""Portable bundle creation, integrity checks and offline restoration."""

import configparser
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import stat
import zipfile

import pytest

from odoo_devops_tools import odoo_compose as odt
from tests.common import cli, ok, make_nested_addons, write_addon_project
from tests.test_git import create_repo, git
from tests.conftest import command
from tests.integration_support import (
    cli as e2e_cli, expect_modules, pg, require, run_scenario, write_ini,
)


def verify_bundle(path: Path):
    with zipfile.ZipFile(path) as archive:
        members = set(archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format"] == "odt-env-workspace-bundle"
        assert manifest["format_version"] == 1
        assert "odoo-project.ini" in members
        assert "wheelhouse/all-requirements.lock.txt" in members
        assert any(name.endswith(".whl") for name in members)
        for name in members:
            assert not {".git", "venv", "odoo-data", "odoo-logs", "odoo-backups"}.intersection(Path(name).parts), name
        expected = {item["path"]: item for item in manifest["files"]}
        assert set(expected) == {n for n in members if not n.endswith("/") and n != "manifest.json"}
        for name, entry in expected.items():
            content = archive.read(name)
            assert len(content) == entry["size"], name
            assert hashlib.sha256(content).hexdigest() == entry["sha256"], name
        assert "db_password = odoo" not in archive.read("odoo-project.ini").decode()
        assert manifest["sources"]["addons"]["oca-web"]["snapshot"]["dirty"]


def bundle(root: Path):
    """Portable bundle: dirty-tree protection, SHA256, tamper rejection, offline restore."""
    ini = write_ini(root / "project.ini")
    source = root / "source"
    source.mkdir()
    e2e_cli("venv", "setup", ini, "--root", source, "--sync", "all", "--build")
    (source / "odoo-addons/oca-web/odt-bundle-dirty-marker.txt").write_text("dirty")
    e2e_cli("venv", "setup", ini, "--root", source, "--build-bundle", "--reuse-wheelhouse", expect_failure=True)
    expected = source / "bundles/source-bundle.zip"
    assert not expected.exists(), "Dirty bundle must be rejected"
    e2e_cli("venv", "setup", ini, "--root", source, "--build-bundle", "--reuse-wheelhouse", "--allow-dirty-bundle")
    require(expected)
    verify_bundle(expected)
    artifact = root / "bundle.zip"
    shutil.copy2(expected, artifact)
    tampered = root / "tampered.zip"
    with zipfile.ZipFile(artifact) as original, zipfile.ZipFile(tampered, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for member in original.infolist():
            content = original.read(member.filename)
            if member.filename == "odoo-project.ini":
                content += b"\n# modified after checksum\n"
            out.writestr(member, content)
    e2e_cli("venv", "setup", "--root", root / "tampered", "--restore-bundle", tampered, expect_failure=True, env={"UV_OFFLINE": "1"})
    assert not list((root / "tampered").iterdir()), "Tampered archive left workspace files"

    # Delete checkout to prove the bundle is self-contained. uv must not access the network.
    shutil.rmtree(source)
    restored = root / "restored"
    e2e_cli("venv", "setup", "--root", restored, "--restore-bundle", artifact,
        "--set", "config:db_password=odoo", "--set", "config:db_name=odoo_bundle", env={"UV_OFFLINE": "1", "PIP_NO_INDEX": "1"})
    require(restored / "odoo/odoo-bin")
    require(restored / "odoo-addons/oca-web/odt-bundle-dirty-marker.txt")
    require(restored / ".odt-env/imported-bundle-manifest.json")
    assert not (restored / "odoo/.git").exists()
    assert not (restored / "odoo-addons/oca-web/.git").exists()
    e2e_cli("venv", "run", "-i", "web_notify,helpdesk_mgmt", "--stop-after-init", cwd=restored)
    expect_modules(lambda sql: pg("odoo_bundle", sql))
    print("Portable bundle integration passed", flush=True)


@pytest.mark.integration
def test_portable_bundle(integration_stack):
    """Create and restore a verified portable bundle without network access."""
    command(*integration_stack, "run", "--rm", "-T", "--no-deps", "runner",
            "python3", "-m", "tests.test_bundle")


def test_bundle_preserves_subdirectory_and_source_root(tmp_path, caplog):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = create_repo(workspace / "odoo-addons/company")
    make_nested_addons(source)
    git(source, "add", ".")
    git(source, "commit", "-qm", "nested addons")
    ini = write_addon_project(workspace, "repo = example.git\nbranch = main\nsubdirectory = src/addons\n")
    cfg = odt.load_project_config(ini, log_resolved=False)
    layout = odt.Layout.from_root(workspace)
    layout.odoo_dir.mkdir()
    odoo_bin = layout.odoo_dir / "odoo-bin"
    odoo_bin.write_bytes(b"#!/usr/bin/env python3\n" + b"# source\n" * 150000)
    odoo_bin.chmod(0o755)
    (layout.odoo_dir / "empty").mkdir()
    (layout.odoo_dir / "__pycache__").mkdir()
    (layout.odoo_dir / "__pycache__/ignored.pyc").touch()
    layout.wheelhouse_dir.mkdir()
    (layout.wheelhouse_dir / "all-requirements.lock.txt").touch()
    wheel = layout.wheelhouse_dir / "example-1-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w", compression=zipfile.ZIP_DEFLATED) as zipped_wheel:
        zipped_wheel.writestr("example.py", "# example\n")
    archive = odt.create_workspace_bundle(layout=layout, cfg=cfg, ini_path=ini,
        output_path=tmp_path / "bundle.zip", vars_overrides=None, ini_overrides=None, allow_dirty=False)
    with zipfile.ZipFile(archive) as zipped:
        assert zipped.namelist()[-1] == "manifest.json"
        assert all("\\" not in info.orig_filename for info in zipped.infolist())
        assert zipped.testzip() is None
        assert all(info.compress_type == zipfile.ZIP_DEFLATED
                   for info in zipped.infolist() if not info.is_dir())
        assert not any("__pycache__" in name or ".git/" in name for name in zipped.namelist())
        assert "odoo/empty/" in zipped.namelist()
    imported = tmp_path / "imported"
    with caplog.at_level("INFO", logger="odoo-compose"):
        imported_ini, manifest = odt.extract_workspace_bundle(archive, imported)
    messages = [record.getMessage() for record in caplog.records]
    phases = ("Importing workspace bundle:", "Reading and validating workspace bundle manifest:",
              "Extracting workspace bundle:", "Verifying workspace bundle contents and SHA-256 checksums",
              "Moving verified bundle contents into workspace:", "Saving imported workspace bundle manifest:",
              "Imported workspace bundle:")
    positions = [next(i for i, message in enumerate(messages) if message.startswith(phase)) for phase in phases]
    assert positions == sorted(positions)
    assert (imported / "odoo/odoo-bin").read_bytes() == odoo_bin.read_bytes()
    assert (imported / "odoo/empty").is_dir()
    assert (imported / "wheelhouse" / wheel.name).read_bytes() == wheel.read_bytes()
    entries = {item["path"]: item for item in manifest["files"]}
    assert entries["odoo/odoo-bin"]["mode"] == stat.S_IMODE(odoo_bin.stat().st_mode)
    if odt.sys.platform != "win32":
        assert stat.S_IMODE((imported / "odoo/odoo-bin").stat().st_mode) == 0o755
        assert stat.S_IMODE(imported_ini.stat().st_mode) == 0o600
    imported_cfg = odt.load_project_config(imported_ini, log_resolved=False)
    spec = imported_cfg.addons["company"]
    assert spec.path == "odoo-addons/company/src/addons"
    assert spec.subdirectory == "."
    assert spec.is_local
    assert "subdirectory" not in imported_ini.read_text()
    imported_layout = odt.Layout.from_root(imported)
    root = imported / "odoo-addons/company"
    assert (root / "root_module/__manifest__.py").is_file()
    assert (root / "requirements.txt").is_file()
    modules = odt._resolve_addon_modules_path(imported_layout, "company", spec)
    assert modules == (root / "src/addons").resolve()
    assert (modules / "nested_module/__manifest__.py").is_file()
    reqs, addon_reqs = odt._sync_addon_sources(imported_layout, imported_cfg, False, Path("python"), False)
    assert reqs == addon_reqs == [modules / "requirements.txt"]
    assert (imported_layout.wheelhouse_dir / "all-requirements.lock.txt").is_file()
    ok(cli("venv", "setup", imported / "odoo-project.ini", "--root", imported, "--no-provisioning-log"))
    conf = configparser.ConfigParser()
    conf.read(imported / "odoo-configs/odoo-server.conf", encoding="utf-8")
    assert str(modules) in conf.get("options", "addons_path").split(",")


def test_bundle_symlinks_and_atomic_output(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ini = workspace / "odoo-project.ini"
    ini.write_text("[odoo]\nversion = 19.0\n", encoding="utf-8")
    cfg = odt.load_project_config(ini, log_resolved=False)
    layout = odt.Layout.from_root(workspace)
    layout.odoo_dir.mkdir()
    (layout.odoo_dir / "odoo-bin").write_bytes(b"odoo")
    directory = layout.odoo_dir / "modules"
    directory.mkdir()
    (directory / "file.txt").write_bytes(b"module")
    try:
        (layout.odoo_dir / "file-link").symlink_to(directory / "file.txt")
        (layout.odoo_dir / "dir-link").symlink_to(directory, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks unavailable")
    layout.wheelhouse_dir.mkdir()
    (layout.wheelhouse_dir / "all-requirements.lock.txt").touch()
    output = tmp_path / "bundle.zip"
    kwargs = dict(layout=layout, cfg=cfg, ini_path=ini, output_path=output,
                  vars_overrides=None, ini_overrides=None, allow_dirty=False)
    odt.create_workspace_bundle(**kwargs)
    imported = tmp_path / "imported"
    odt.extract_workspace_bundle(output, imported)
    for relative in ("file-link", "dir-link/file.txt"):
        path = imported / "odoo" / relative
        assert path.read_bytes() == b"module"
        assert not path.is_symlink()
    assert not (imported / "odoo/dir-link").is_symlink()
    assert (imported / "odoo-addons").is_dir()
    original = output.read_bytes()
    bad_link = layout.odoo_dir / "bad-link"
    for target, error in ((tmp_path, "outside its source tree"),
                          (layout.odoo_dir, "cyclic directory symlink")):
        bad_link.symlink_to(target, target_is_directory=True)
        with pytest.raises(Exception, match=error):
            odt.create_workspace_bundle(**kwargs)
        bad_link.unlink()
        assert output.read_bytes() == original
        assert not list(tmp_path.glob(".bundle.zip.*.tmp"))


@pytest.mark.parametrize("name, error", [
    ("../escape", "Unsafe path"), ("/odoo/file", "Unsafe path"),
    ("odoo/a/../outside", "Unsafe path"), ("odoo//x", "Unsafe path"),
    ("odoo/./x", "Unsafe path"), ("odoo\\file", "Unsafe path"),
    ("odoo/C:outside.txt", "Unsafe path"), ("odoo/file.txt:stream", "Unsafe path"),
    ("odoo/dir/D:/outside.txt", "Unsafe path"), ("odoo/CON", "Unsafe path"),
    ("odoo/dir/nul.txt", "Unsafe path"), ("odoo/COM¹.txt", "Unsafe path"),
    ("odoo/LPT9", "Unsafe path"), ("odoo/trailing.", "Unsafe path"),
    ("odoo/trailing ", "Unsafe path"), ("odoo/a?b", "Unsafe path"),
    ("odoo/a\x00b", "Unsafe path"), ("other/file", "Unsupported"),
])
def test_bundle_rejects_unsafe_paths(name, error):
    with pytest.raises(Exception, match=error):
        odt._validate_bundle_member(zipfile.ZipInfo(name))


def test_bundle_extraction_checks_resolved_destination(tmp_path):
    staging = tmp_path / "stage"
    staging.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (staging / "odoo").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlinks unavailable")
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("odoo/file.txt", "unsafe")
    with zipfile.ZipFile(data) as archive:
        with pytest.raises(Exception, match="Unsafe path"):
            odt._extract_bundle_to_staging(archive, staging)
    assert not list(outside.iterdir())


def test_bundle_extraction_rejects_case_collision_on_windows(tmp_path, monkeypatch):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("odoo/File.txt", "first")
        archive.writestr("odoo/file.txt", "second")
    monkeypatch.setattr(odt.sys, "platform", "win32")
    with zipfile.ZipFile(data) as archive:
        with pytest.raises(Exception, match="Duplicate path"):
            odt._extract_bundle_to_staging(archive, tmp_path)


def test_portable_bundle_preserves_literal_ini_references(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    neutralize_dir = workspace / "neutralize"
    neutralize_dir.mkdir()
    (neutralize_dir / "01-custom.sql").write_text("SELECT 1;", encoding="utf-8")
    external_dir = tmp_path / "external-neutralization"
    external_dir.mkdir()
    (external_dir / "02-custom.sql").write_text("SELECT 2;", encoding="utf-8")
    ini = workspace / "odoo-project.ini"
    ini.write_text(r"""[odoo]
version = 19.0

[vars]
literal = \${missing}
slash = \\\${missing}

[config]
db_password = secret

[system_parameters]
custom.setting = arbitrary-secret
""" + f"\n[neutralize]\npaths =\n    {neutralize_dir}\n    {external_dir}\n", encoding="utf-8")
    original_ini = ini.read_bytes()
    cfg = odt.load_project_config(ini, log_resolved=False)
    layout = odt.Layout.from_root(workspace)
    layout.odoo_dir.mkdir()
    (layout.odoo_dir / "odoo-bin").touch()
    layout.wheelhouse_dir.mkdir()
    (layout.wheelhouse_dir / "all-requirements.lock.txt").touch()
    bundle = odt.create_workspace_bundle(layout=layout, cfg=cfg, ini_path=ini,
        output_path=tmp_path / "bundle.zip", vars_overrides=None, ini_overrides=None, allow_dirty=False)
    with zipfile.ZipFile(bundle) as archive:
        bundled_ini = archive.read("odoo-project.ini").decode("utf-8")
        assert "[neutralize]" not in bundled_ini
        assert str(neutralize_dir) not in bundled_ini
        assert str(external_dir) not in bundled_ini
        assert not any(name.endswith(("01-custom.sql", "02-custom.sql")) for name in archive.namelist())
    imported, _ = odt.extract_workspace_bundle(bundle, tmp_path / "imported")
    assert ini.read_bytes() == original_ini
    assert not (imported.parent / "neutralize").exists()
    original = odt._read_ini(ini, log_overrides=False)
    restored = odt._read_ini(imported, log_overrides=False)
    for key in ("literal", "slash"):
        assert restored.get("vars", key) == original.get("vars", key)
    assert restored.get("vars", "literal") == "${missing}"
    assert restored.get("config", "db_password") == ""
    assert original.has_section("neutralize")
    assert not restored.has_section("neutralize")
    assert not restored.has_section("system_parameters")
    assert "arbitrary-secret" not in imported.read_text(encoding="utf-8")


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
    manifest = {"files": [
        {"path": path.relative_to(tmp_path).as_posix(), "size": path.stat().st_size,
         "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        for path in (tmp_path / "odoo-project.ini", lock)
    ]}
    odt._verify_extracted_bundle(tmp_path, manifest)
    lock.write_bytes(b"package==2\n")
    with pytest.raises(Exception, match="checksum failed"):
        odt._verify_extracted_bundle(tmp_path, manifest)


if __name__ == "__main__":
    run_scenario(bundle)
