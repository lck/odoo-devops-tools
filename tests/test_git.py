"""Git source selection and data-loss protections, using local repositories only."""

from __future__ import annotations

import configparser
import logging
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

    def test_explicit_sync_all_clones_odoo_even_in_image_mode(self):
        self.config()
        self.setup_ws("docker", "--sync-all")
        self.assertTrue((self.ws / "odoo/odoo-bin").exists())
        self.assertTrue((self.ws / "odoo-addons/one/marker.txt").exists())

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
    output = ok(cli("docker", "setup", workspace / "odoo-project.ini", "--root", workspace, "--sync-addons", "--create-docker-deploy",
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
