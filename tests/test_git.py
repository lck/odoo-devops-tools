"""Git source selection and data-loss protections, using local repositories only."""

from __future__ import annotations

import configparser
import io
import logging
import subprocess
import unittest
from unittest.mock import patch
from pathlib import Path

import pytest

from odoo_devops_tools import odoo_compose as odt

from tests.common import DEFAULT_INI, WorkspaceTest, cli, fails, ok, run, make_nested_addons, write_addon_project

GIT_ENV = dict(GIT_AUTHOR_NAME="CI", GIT_AUTHOR_EMAIL="ci@example.test", GIT_COMMITTER_NAME="CI", GIT_COMMITTER_EMAIL="ci@example.test", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="maintenance.auto", GIT_CONFIG_VALUE_0="false")


def git(repo, *args):
    return ok(run("git", "-C", repo, *args, env=GIT_ENV))


def create_repo(path: Path, *, odoo=False) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    (path / "marker.txt").write_text("initial\n")
    if odoo:
        (path / "odoo-bin").write_text("#!/usr/bin/env python3\n")
        (path / "requirements.txt").write_text("")
    git(path, "add", ".")
    git(path, "commit", "-qm", "initial")
    return path


class GitSourceSelection(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.odoo = create_repo(self.root / "fixture-odoo", odoo=True)
        self.addon = create_repo(self.root / "fixture-addons")

    def config(self, odoo="git", addon="git", docker_source="image"):
        odoo_line = f"repo = {self.odoo}\nbranch = main\n" if odoo == "git" else f"path = {self.odoo}\n"
        addons_line = f"repo = {self.addon}\nbranch = main\n" if addon == "git" else f"path = {self.addon}\n"
        self.project("[odoo]\nversion = 19.0\n" + odoo_line + "[addons.one]\n" + addons_line + f"[docker]\nodoo_source = {docker_source}\n")

    def test_auto_sync_selects_sources_for_each_workflow(self):
        for flow, source, need_odoo in (("venv", "image", True), ("docker", "image", False), ("docker", "workspace", True)):
            with self.subTest(flow=flow, source=source):
                ws = self.root / (flow + "-" + source)
                ws.mkdir()
                self.project("[odoo]\nversion = 19.0\n" + f"repo = {self.odoo}\nbranch = main\n" + f"[addons.one]\nrepo = {self.addon}\nbranch = main\n" + f"[docker]\nodoo_source = {source}\n", ws)
                ok(cli(flow, "setup", ws / "odoo-project.ini", "--root", ws, "--sync", "--no-provisioning-log"))
                self.assertTrue((ws / "odoo-addons/one/marker.txt").exists())
                self.assertEqual((ws / "odoo/odoo-bin").exists(), need_odoo)

    def test_inspect_effective_workspace(self):
        for flow in ("docker", "venv"):
            with self.subTest(flow=flow):
                ws = self.root / f"runtime-{flow}"
                self.project(
                    "[odoo]\nversion = 19.0\n" + f"repo = {self.odoo}\nbranch = main\n"
                    + f"[addons.one]\nrepo = {self.addon}\nbranch = main\n"
                    + "[config]\ndb_name = effective_db\nhttp_port = 8071\ndb_password = private_value\n", ws,
                )
                setup_flags = ("--no-provisioning-log",) if flow == "docker" else ()
                ok(cli(flow, "setup", "-r", ws, "--sync", *setup_flags))
                addon = ws / "odoo-addons/one"
                commit = git(addon, "rev-parse", "HEAD").strip()[:12]
                (addon / "marker.txt").write_text("modified")
                self.project(f"[workspace]\nroot = {ws.name}\n[odoo]\nversion = 19.0\n[config]\ndb_name = project_db\n", self.root)
                (ws / "odoo-project.override.ini").write_text("[config]\ndb_name = ignored_db\n")
                before = {p.relative_to(ws): (p.read_bytes(), p.stat().st_mtime_ns)
                          for p in ws.rglob("*") if p.is_file()}
                # Exercise routing from the project directory and direct workspace selection.
                args = ("-r", ws) if flow == "docker" else ()
                output = ok(cli(flow, "inspect", *args, cwd=self.root,
                                env={"RESTIC_BIN": ws / "missing-restic"}))
                self.assertIn(str(ws.resolve()), output)
                self.assertIn("effective_db", output)
                self.assertIn("8071", output)
                self.assertRegex(output, rf"one\s+git\s+main\s+{commit}\s+modified")
                self.assertIn(str(addon.resolve()), output)
                for section in ("Directories", "Artifacts", "Last provisioning"):
                    self.assertIn("\n" + section + "\n", output)
                if flow == "docker":
                    self.assertRegex(output, r"Docker Compose:\s+available")
                    self.assertIn("Docker volume (odoo-data)", output)
                    self.assertIn("Not recorded", output)
                else:
                    self.assertRegex(output, r"Managed Python:\s+true")
                    self.assertRegex(output, r"Working tree:\s+clean")
                    self.assertRegex(output, r"Dependency lock:\s+missing")
                    self.assertRegex(output, r"Restic:\s+not available")
                    self.assertRegex(output, r"Timestamp:\s+\d{4}-\d{2}-\d{2}")
                self.assertRegex(output, r"Source:\s+image" if flow == "docker" else r"Interpreter:\s+.+")
                for value in ("private_value", "ignored_db", "project_db"):
                    self.assertNotIn(value, output)
                after = {p.relative_to(ws): (p.read_bytes(), p.stat().st_mtime_ns)
                         for p in ws.rglob("*") if p.is_file()}
                self.assertEqual(before, after)

    def test_explicit_sync_all_clones_odoo_even_in_image_mode(self):
        self.config()
        self.setup_ws("docker", "--sync", "all")
        self.assertTrue((self.ws / "odoo/odoo-bin").exists())
        self.assertTrue((self.ws / "odoo-addons/one/marker.txt").exists())

    def test_force_sync_selectively_reclones_and_preserves_normal_sync(self):
        for flow, flags, expected in (
            ("docker", ("--sync-force", "odoo"), ("force", "none")),
            ("venv", ("--sync-force", "addons"), ("none", "force")),
            ("docker", ("--sync-force", "all"), ("force", "force")),
            ("venv", ("--sync-force",), ("force", "force")),
            ("docker", ("--sync", "--sync-force", "addons"), ("normal", "force")),
            ("venv", ("--sync-force", "odoo", "--sync"), ("force", "normal")),
            ("docker", ("--sync", "all", "--sync-force", "addons"), ("normal", "force")),
        ):
            with self.subTest(flow=flow, flags=flags):
                self.config(docker_source="workspace")
                self.setup_ws(flow, "--sync", "all")
                # CLI workspace resolution expands Windows short (8.3) paths.
                workspace = self.ws.resolve()
                paths = (workspace / "odoo", workspace / "odoo-addons/one")
                # A local Git configuration marker survives normal fetch/checkout,
                # but is lost on reclone. Dirty files are only added to force targets.
                for path, mode in zip(paths, expected):
                    git(path, "config", "odt.test-marker", "keep")
                    if mode == "force":
                        (path / "marker.txt").write_text("discard me")
                output = self.setup_ws(flow, *flags)
                for path, mode in zip(paths, expected):
                    self.assertEqual((path / "marker.txt").read_text(), "initial\n")
                    marker = run("git", "-C", path, "config", "--get", "odt.test-marker")
                    self.assertEqual(marker.returncode, 1 if mode == "force" else 0)
                    self.assertEqual(output.count(f"Force sync: removing {path} before cloning"), int(mode == "force"))
                    self.assertEqual(sum(f" -> {path} (branch=" in line for line in output.splitlines()), int(mode != "none"))

    def test_force_auto_respects_docker_image_mode_and_explicit_local_sources(self):
        self.config(docker_source="image")
        self.setup_ws("docker", "--sync-force")
        self.assertFalse((self.ws / "odoo").exists())
        self.assertTrue((self.ws / "odoo-addons/one/.git").is_dir())
        self.config(odoo="local", addon="local", docker_source="workspace")
        self.setup_ws("docker", "--sync-force", "all")
        self.assertEqual((self.odoo / "marker.txt").read_text(), "initial\n")
        self.assertEqual((self.addon / "marker.txt").read_text(), "initial\n")
        self.assertTrue((self.odoo / ".git").is_dir())
        self.assertTrue((self.addon / ".git").is_dir())

    def test_force_sync_checks_all_destinations_before_removing_repositories(self):
        self.config(docker_source="workspace")
        self.setup_ws("docker", "--sync", "all")
        odoo_path = self.ws / "odoo"
        (odoo_path / "marker.txt").write_text("keep me")
        # An unknown non-Git directory must not be deleted even with force.
        unsafe = self.ws / "odoo-addons/unsafe"
        unsafe.mkdir()
        (unsafe / "keep.txt").write_text("keep me")
        with (self.ws / "odoo-project.ini").open("a") as f:
            f.write(f"\n[addons.unsafe]\nrepo = {self.addon}\nbranch = main\n")
        fails(self.invoke("docker", "setup", "--sync-force", "all"), "Refusing to remove a non-Git directory")
        self.assertEqual((odoo_path / "marker.txt").read_text(), "keep me")
        self.assertEqual((unsafe / "keep.txt").read_text(), "keep me")

    def test_force_sync_does_not_delete_local_path_inside_managed_checkout(self):
        self.config(docker_source="workspace")
        self.setup_ws("docker", "--sync", "all")
        local = self.ws / "odoo/local-addons"
        local.mkdir()
        (local / "keep.txt").write_text("keep me")
        with (self.ws / "odoo-project.ini").open("a") as f:
            f.write(f"\n[addons.local]\npath = {local}\n")
        fails(self.invoke("docker", "setup", "--sync-force", "odoo"), "overlaps a configured local source")
        self.assertEqual((local / "keep.txt").read_text(), "keep me")

    def test_force_sync_refuses_symlink_destination(self):
        self.config(docker_source="workspace")
        try:
            (self.ws / "odoo").symlink_to(self.odoo, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable")
        fails(self.invoke("venv", "setup", "--sync-force", "odoo"), "Unsafe force-sync destination")
        self.assertTrue((self.odoo / ".git").is_dir())
        self.assertEqual((self.odoo / "marker.txt").read_text(), "initial\n")

    def test_local_sources_are_not_cloned(self):
        self.config(odoo="local", addon="git")
        self.setup_ws("venv", "--sync")
        self.assertFalse((self.ws / "odoo/.git").exists())
        self.assertTrue((self.ws / "odoo-addons/one/marker.txt").exists())
        fresh = self.root / "all-local"
        fresh.mkdir()
        self.project("[odoo]\nversion = 19.0\npath = " + str(self.odoo) + "\n[addons.one]\npath = " + str(self.addon) + "\n", fresh)
        ok(cli("venv", "setup", fresh / "odoo-project.ini", "--root", fresh, "--sync", "--no-provisioning-log"))
        self.assertFalse((fresh / "odoo-addons/one/.git").exists())

    def test_ini_includes_select_git_sources(self):
        self.project(DEFAULT_INI)
        extra = self.root / "addons.ini"
        extra.write_text(f"[addons.one]\nrepo = {self.addon}\nbranch = main\n")
        ok(cli("docker", "setup", self.ws / "odoo-project.ini", "--root", self.ws, "-i", extra, "--sync", "--no-provisioning-log"))
        self.assertTrue((self.ws / "odoo-addons/one/marker.txt").is_file())

    def test_variable_override_selects_workspace_odoo(self):
        self.config(docker_source="image")
        config = (self.ws / "odoo-project.ini").read_text()
        config += "[vars]\nsource = image\n"
        config = config.replace("odoo_source = image", "odoo_source = ${vars:source}")
        self.project(config)
        self.setup_ws("docker", "-e", "source=workspace", "--sync")
        self.assertTrue((self.ws / "odoo/odoo-bin").exists())

    def test_explicit_git_commit_pins_workspace_source(self):
        old = git(self.odoo, "rev-parse", "HEAD").strip()
        (self.odoo / "marker.txt").write_text("new version")
        git(self.odoo, "add", ".")
        git(self.odoo, "commit", "-qm", "new version")
        self.project(f"[odoo]\nversion = 19.0\nrepo = {self.odoo}\nbranch = main\ncommit = {old}\n")
        self.setup_ws("venv", "--sync")
        self.assertEqual(git(self.ws / "odoo", "rev-parse", "HEAD").strip(), old)
        self.assertEqual((self.ws / "odoo/marker.txt").read_text(), "initial\n")

    def test_unpublished_local_commit_is_never_reset(self):
        # One representative protected repository; shallow + both types below.
        self.config(docker_source="workspace")
        self.setup_ws("docker", "--sync")
        checkout = self.ws / "odoo"
        (checkout / "unpublished.txt").write_text("keep me")
        git(checkout, "add", ".")
        git(checkout, "commit", "-qm", "local unpublished")
        tip = git(checkout, "rev-parse", "HEAD").strip()
        fails(self.invoke("docker", "setup", "--sync", "--no-provisioning-log"), "Refusing to reset local Git branch")
        self.assertEqual(git(checkout, "rev-parse", "HEAD").strip(), tip)
        self.assertTrue((checkout / "unpublished.txt").exists())

    def test_dirty_checkout_is_not_overwritten(self):
        self.config(docker_source="workspace")
        self.setup_ws("docker", "--sync")
        (self.ws / "odoo/marker.txt").write_text("uncommitted")
        fails(self.invoke("docker", "setup", "--sync", "--no-provisioning-log"))
        self.assertEqual((self.ws / "odoo/marker.txt").read_text(), "uncommitted")

    def test_shallow_clone_fast_forward_and_divergence(self):
        # Tests real fetch/branch decisions without network calls.
        upstream = self.root / "upstream"
        create_repo(upstream, odoo=True)
        bare = self.root / "origin.git"
        ok(run("git", "clone", "-q", "--bare", upstream, bare, env=GIT_ENV))
        repo_url = bare.resolve().as_uri()
        self.project(f"[odoo]\nversion = 19.0\nrepo = {repo_url}\nbranch = main\nshallow = true\n[docker]\nodoo_source = workspace\n")
        self.setup_ws("docker", "--sync")
        checkout = self.ws / "odoo"
        self.assertEqual(git(checkout, "rev-parse", "--is-shallow-repository").strip(), "true")
        # Local unpublished commit is protected even after changing checkout branch.
        (checkout / "local.txt").write_text("mine")
        git(checkout, "add", ".")
        git(checkout, "commit", "-qm", "local")
        tip = git(checkout, "rev-parse", "HEAD").strip()
        git(checkout, "switch", "-q", "-c", "other")
        fails(self.invoke("docker", "setup", "--sync", "--no-provisioning-log"), "Refusing to reset local Git branch")
        self.assertEqual(git(checkout, "rev-parse", "main").strip(), tip)
        git(checkout, "switch", "-q", "main")
        git(checkout, "push", "-q", "origin", "main")
        self.setup_ws("docker", "--sync")
        publisher = self.root / "publisher"
        ok(run("git", "clone", "-q", bare, publisher, env=GIT_ENV))
        (publisher / "marker.txt").write_text("remote")
        git(publisher, "add", ".")
        git(publisher, "commit", "-qm", "remote")
        git(publisher, "push", "-q", "origin", "main")
        remote_tip = git(publisher, "rev-parse", "HEAD").strip()
        self.setup_ws("docker", "--sync")
        self.assertEqual(git(checkout, "rev-parse", "HEAD").strip(), remote_tip)
        (checkout / "divergent.txt").write_text("mine again")
        git(checkout, "add", ".")
        git(checkout, "commit", "-qm", "divergent")
        new_tip = git(checkout, "rev-parse", "HEAD").strip()
        (publisher / "marker.txt").write_text("another remote")
        git(publisher, "add", ".")
        git(publisher, "commit", "-qm", "remote 2")
        git(publisher, "push", "-q", "origin", "main")
        fails(self.invoke("docker", "setup", "--sync", "--no-provisioning-log"), "Refusing to reset local Git branch")
        self.assertEqual(git(checkout, "rev-parse", "HEAD").strip(), new_tip)


def test_nested_addon_cli_workflows(tmp_path):
    source = create_repo(tmp_path / "repository")
    make_nested_addons(source)
    git(source, "add", ".")
    git(source, "commit", "-qm", "nested addons")
    options = f"repo = {source.as_posix()}\nbranch = main\n"

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    # Exercise --set on the actual CLI; setup must persist the option for later use.
    ini = write_addon_project(workspace, options)
    output = ok(cli("docker", "setup", workspace / "odoo-project.ini", "--root", workspace, "--sync", "addons", "--create-docker-deploy",
           "--set", "addons.company:subdirectory=src/addons", "--no-provisioning-log"))
    root = workspace / "odoo-addons/company"
    assert (root / "root_module/__manifest__.py").is_file()
    assert (root / ".git").is_dir()
    assert f"Using requirements.txt for [addons.company]: {root.resolve() / 'src/addons/requirements.txt'}" in output
    assert "Ignoring requirements.txt" not in output
    layout = odt.Layout.from_root(workspace)
    cfg = odt.load_project_config(ini, log_resolved=False)
    assert cfg.addons["company"].subdirectory == "src/addons"
    expected = root / "src/addons"
    mount = odt._compose_host_path(layout, expected)
    compose = (workspace / "compose.yaml").read_text()
    assert f'source: "{mount}"' in compose
    assert f'target: "{odt._DOCKER_ADDONS_CONTAINER_ROOT}/company"' in compose
    assert f"addons_path = {odt._DOCKER_ADDONS_CONTAINER_ROOT}/company" in (
        workspace / "docker/local/configs/odoo.conf").read_text()
    assert (workspace / "docker/deploy/addons/nested_module/__manifest__.py").is_file()
    assert not (workspace / "docker/deploy/addons/root_module").exists()
    for context in ("local", "deploy"):
        reqs = (workspace / f"docker/{context}/requirements/all-requirements.in.txt").read_text()
        assert "nested-package==2" in reqs
        for ignored in ("root-package", "intermediate-package", "module-package"):
            assert ignored not in reqs

    # Without syncing again, native setup must reuse the existing directory and dependencies.
    ok(cli("venv", "setup", workspace / "odoo-project.ini", "--root", workspace, "--no-provisioning-log"))
    conf = configparser.ConfigParser()
    conf.read(workspace / "odoo-configs/odoo-server.conf", encoding="utf-8")
    paths = conf.get("options", "addons_path").split(",")
    assert str(expected.resolve()) in paths
    assert str(root.resolve()) not in paths
    reqs, addon_reqs = odt._sync_addon_sources(layout, cfg, False, Path("python"), False)
    assert reqs == addon_reqs == [expected.resolve() / "requirements.txt"]


def test_root_requirements_collected_only_once(tmp_path):
    source = tmp_path / "local"
    make_nested_addons(source)
    ini = write_addon_project(tmp_path, "path = local\n")
    cfg = odt.load_project_config(ini, log_resolved=False)
    reqs, addon_reqs = odt._sync_addon_sources(odt.Layout.from_root(tmp_path), cfg, True, None, False)
    assert reqs == addon_reqs == [source.resolve() / "requirements.txt"]


def test_local_path_directly_selects_addons(tmp_path):
    source = tmp_path / "local"
    modules = make_nested_addons(source)
    ini = write_addon_project(tmp_path, "path = local/src/addons\n")
    layout = odt.Layout.from_root(tmp_path)
    cfg = odt.load_project_config(ini, log_resolved=False)
    assert odt._resolve_addon_modules_path(layout, "company", cfg.addons["company"]) == modules.resolve()
    reqs, addon_reqs = odt._sync_addon_sources(layout, cfg, True, None, False)
    assert reqs == addon_reqs == [modules.resolve() / "requirements.txt"]
    ok(cli("docker", "setup", tmp_path / "odoo-project.ini", "--root", tmp_path, "--create-docker-deploy", "--no-provisioning-log"))
    assert (tmp_path / "docker/deploy/addons/nested_module/__manifest__.py").is_file()
    assert not (tmp_path / "docker/deploy/addons/root_module").exists()


@pytest.mark.parametrize("source_type", ["repo", "repo-subdirectory", "local"])
@pytest.mark.parametrize("selected_exists", [True, False])
def test_only_selected_requirements_are_collected(tmp_path, caplog, monkeypatch, source_type, selected_exists):
    source = tmp_path / "odoo-addons/company"
    nested = make_nested_addons(source)
    if source_type == "repo":
        options = "repo = example.git\nbranch = main\n"
        selected = source
    elif source_type == "repo-subdirectory":
        options = "repo = example.git\nbranch = main\nsubdirectory = src/addons\n"
        selected = nested
    else:
        options = "path = odoo-addons/company/src/addons\n"
        selected = nested
    selected_req = selected / "requirements.txt"
    if not selected_exists:
        selected_req.unlink()
    ini = write_addon_project(tmp_path, options)
    cfg = odt.load_project_config(ini, log_resolved=False)
    layout = odt.Layout.from_root(tmp_path)
    def unexpected_walk(*args, **kwargs):
        pytest.fail("Addon requirements collection must not scan the source tree")

    with monkeypatch.context() as patch, caplog.at_level(logging.INFO, logger=odt._logger.name):
        patch.setattr(odt.os, "walk", unexpected_walk)
        reqs, addon_reqs = odt._sync_addon_sources(layout, cfg, False, Path("python"), True)
    assert reqs == addon_reqs == ([selected_req.resolve()] if selected_exists else [])

    records = [record for record in caplog.records
               if "requirements.txt" in record.getMessage()]
    assert [record.getMessage() for record in records] == (
        [f"Using requirements.txt for [addons.company]: {selected_req.resolve()}"]
        if selected_exists else []
    )
    assert all(record.levelno == logging.INFO for record in records)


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


class GitProgress(unittest.TestCase):
    def test_clone_and_fetch_stream_progress_on_tty(self):
        for action in ("clone", "fetch"):
            with self.subTest(action=action):
                def spawn(*args, **kwargs):
                    kwargs["stdout"].write("ok\n")
                    proc = process.return_value.__enter__.return_value
                    proc.stderr = iter(["Cloning https://user:git-secret@example.com/repo.git\n"])
                    proc.wait.return_value = 0
                    return process.return_value

                with patch.object(odt.sys, "stderr") as stderr, \
                        patch.object(odt.subprocess, "Popen") as process:
                    process.side_effect = spawn
                    stderr.isatty.return_value = True
                    self.assertEqual(odt._run(["git", action, "origin"]), "ok")
                args, kwargs = process.call_args
                self.assertEqual(args[0][:5], ["git", "-c", "maintenance.auto=false", action, "--progress"])
                self.assertEqual(kwargs["stderr"], subprocess.PIPE)
                stderr.write.assert_called_once_with("Cloning https://******@example.com/repo.git\n")
                stderr.flush.assert_called_once()

    def test_noninteractive_git_is_captured(self):
        result = subprocess.CompletedProcess([], 0, "ok\n", "finished\n")
        with patch.object(odt.sys, "stderr") as stderr, \
                patch.object(odt.subprocess, "run", return_value=result) as run:
            stderr.isatty.return_value = False
            self.assertEqual(odt._run(["git", "fetch", "origin"]), "ok")
        args, kwargs = run.call_args
        self.assertNotIn("--progress", args[0])
        self.assertEqual(kwargs["stderr"], subprocess.PIPE)

    def test_other_git_operations_stay_captured_on_tty(self):
        result = subprocess.CompletedProcess([], 0, "deadbeef\n", "")
        with patch.object(odt.sys, "stderr") as stderr, \
                patch.object(odt.subprocess, "run", return_value=result) as run:
            stderr.isatty.return_value = True
            self.assertEqual(odt._run(["git", "rev-parse", "HEAD"]), "deadbeef")
        args, kwargs = run.call_args
        self.assertNotIn("--progress", args[0])
        self.assertEqual(kwargs["stderr"], subprocess.PIPE)


def test_git_error_output_is_redacted(monkeypatch, caplog):
    url = "https://user:git-secret@example.com/repo.git"
    cmd = ["git", "clone", url, "target"]
    monkeypatch.setenv("ODT_GIT_PROGRESS", "0")
    monkeypatch.setattr(odt.sys, "stderr", io.StringIO())
    monkeypatch.setattr(odt.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        cmd, 1, f"Fetching {url}", f"fatal: failed {url}"))
    with caplog.at_level("INFO", logger="odoo-compose"):
        with pytest.raises(Exception) as exc:
            odt._run(cmd)
    assert "git-secret" not in str(exc.value)
    assert "git-secret" not in caplog.text
    assert "https://******@example.com/" in caplog.text
