# Changelog

## 1.29.5 (2026-12-16)

### Changed

- Optimize workspace bundle creation.

## 1.29.4 (2026-12-15)

### Changed

- Enhance workspace inspection output.

## 1.29.3 (2026-12-15)

### Added

- Add `inspect` to display the effective workspace environment in both workflows.

## 1.29.2 (2026-12-15)

### Added

- Support automatic project configuration overrides via `odoo-project.override.ini`.

## 1.29.1 (2026-12-15)

### Fixed

- Exclude the `[neutralize]` configuration section from portable workspace bundles.

## 1.29.0 (2026-12-14)

### Changed

- Unify Docker and Venv setup builds with `--build`.
- Simplify Git synchronization with `--sync` and `--sync-force`.
- Allow selective Docker image updates with `--pull [SERVICE ...]`.
- Refactor workspace lifecycle commands.

## 1.28.4 (2026-12-12)

### Added

- Add `psql` for direct PostgreSQL access in both workflows.
- Install Mailpit and Restic locally with `venv setup --install-tools`.

### Removed

- Remove the `--dry-run` option from `neutralize`.

## 1.28.3 (2026-12-08)

### Fixed

- Prevent accidental use of the wrong Docker containers by enforcing a consistent project name.

## 1.28.2 (2026-12-05)

### Added

- Apply Odoo system parameters from `[system_parameters]` using `set-system-parameters` in both workflows.

## 1.28.1 (2026-12-04)

### Fixed

- Allow an explicit Docker Compose project name via `[docker] project_name` to preserve existing containers and volumes.

## 1.28.0 (2026-12-04)

### Added

- Configurable workspace directory via `[workspace] root` and `-r / --root`.
- Built-in INI path variables `${workspace}`, `${project}` and `${cwd}`.
- Support for multiple neutralization script directories.

## 1.27.5 (2026-12-01)

### Added

- Added an `init` command to create new Odoo projects from a predefined project template.

## 1.27.4 (2026-11-30)

### Added

- Support an optional `subdirectory` for Git addon repositories.

## 1.27.3 (2026-11-25)

### Refactored

- Refactor code without changing existing functionality.

## 1.27.2 (2026-11-15)

### Documentation

- Update Commands Usage.

## 1.27.1 (2026-11-12)

### Changed

- Use uv to manage and run tests.

## 1.27.0 (2026-11-12)

### Changed

- Require an explicit `docker` or `venv` prefix for all commands.
- Migrate tests to pytest.

## 1.26.0 (2026-11-07)

### Added

- Add `odoo-compose venv` as the preferred CLI for native Python virtualenv workflows.

### Compatibility

- Preserve `odoo-compose-venv` as a backward-compatible entry point.

## 1.25.4 (2026-11-04)

### Fixed

- Prevent Git synchronization from overwriting local branches with unpublished commits.

## 1.25.3 (2026-10-31)

### Added

- Add `setup --sync` option.

## 1.25.2 (2026-10-30)

### Added

- Add `up`, `down`, and `status` lifecycle commands.

## 1.25.1 (2026-10-26)

### Fixed

- Fix Odoo startup failures in Docker caused by Windows CRLF line endings in `odoo-bin`.

## 1.25.0 (2026-10-25)

### Added

- Add shell completion for Bash, Zsh, Fish and PowerShell.

### Changed

- Migrate all generated scripts to CLI commands.
- Replace `--init` and implicit provisioning with `setup` for workspace creation and updates.

### Removed

- Remove generated scripts in favor of CLI commands.

## 1.24.6 (2026-10-20)

### Fixed

- Fix INI configuration persistence, interpolation and escaping.

## 1.24.5 (2026-10-20)

### Added

- Add a configurable Docker Compose restart policy.

### Fixed

- Preserve escaped dollar signs in generated INI files

## 1.24.4 (2026-10-18)

### Added

- Add Docker Compose `healthchecks` for PostgreSQL and Odoo.
- Add configurable CPU and memory limits for Docker Compose services.
- Add versioned Docker Compose header with SHA256 checksums and timestamp.

## 1.24.3 (2026-10-17)

### Fixed

- Prevent Dockerfile injection via `base_image` validation.
- Prevent unsafe Git addon paths from escaping workspace.
- Prevent unsafe database names from causing data loss.
- Respect custom `data_dir` in filestore backup and restore scripts.

## 1.24.2 (2026-10-13)

### Changed

- Restrict `--no-data-dir` option to venv workflow.

## 1.24.1 (2026-10-13)

### Documentation

- Update Usage.

## 1.24.0 (2026-10-13)

### Added

- Generate a stable workspace-specific `db_name` when omitted in the venv workflow.
- Add a dedicated `odoo-compose-venv` CLI for native Odoo configuration and scripts.
- Generate native shell/batch database, filestore, restic and neutralization helpers with the same interface as Docker.
- Add support for configurable Restic and Mailpit versions in Docker configuration.

### Changed

- Make `odoo-compose` Docker-only and generate native configuration/scripts only with `odoo-compose-venv`.
- Rename `mailpit` to `mailpit_enabled` in Docker configuration.

### Removed

- Remove the `--no-local-docker` option in favor of `odoo-compose-venv`.
- Remove ODOO_DB_NAME support; database name is now configured exclusively via odoo-project.ini.

### Fixed

- Fix Git branch switching in shallow clones with `single_branch=True`. 

## 1.23.12 (2026-10-08)

### Changed

- Use direct PostgreSQL commands for legacy Docker database neutralization.

## 1.23.11 (2026-10-08)

### Added

- Add support for running custom SQL scripts during Docker database neutralization.

## 1.23.10 (2026-10-07)

### Added

- Add configurable read-write Docker shares.
- Add configurable PostgreSQL version to the local Docker workflow.

### Changed

- Show verbose output during Docker database restores.

## 1.23.9 (2026-10-06)

### Added

- Allow Unix Docker helpers to run Docker through `sudo` via `ODOO_DOCKER_SUDO=1`.

## 1.23.8 (2026-10-06)

### Fixed

- Prevent Docker helpers from rebuilding or starting dependencies.

## 1.23.7 (2026-10-06)

### Added

- Add optional Mailpit support to the local Docker workflow.

## 1.23.6 (2026-10-05)

### Fixed

- Ensure Docker run, shell, and update helpers build the Odoo image when needed and start required dependencies.

## 1.23.5 (2026-10-05)

### Added

- Add Docker run helper.

## 1.23.4 (2026-10-05)

### Added

- Add Docker shell and database update helpers.

## 1.23.3 (2026-10-03)

### Documentation

- Update Usage.

## 1.23.2 (2026-10-03)

### Added

- Add `--init` as the preferred project initialization option while keeping `--init-project` as a compatibility alias.

## 1.23.1 (2026-10-03)

### Added

- Add `--copy` / `--move` semantics to generated Docker database restore helpers.
- Add Docker database neutralization helpers.

## 1.23.0 (2026-09-29)

### Added

- Add `odoo-compose` as the primary CLI command while keeping `odt-env` as a backward-compatible alias.

## 1.22.0 (2026-09-29)

### Added

- Add Odoo 20.0 support.

## 1.21.4 (2026-09-27)

### Changed

- Require `--force` when restoring over an existing Docker database or filestore.

## 1.21.3 (2026-09-27)

### Fixed

- Prevent base-image Odoo code from mixing with workspace Odoo in Docker.

## 1.21.2 (2026-09-26)

### Added

- Log the version at startup and in the summary report.

## 1.21.1 (2026-09-26)

### Added

- Add `[virtualenv].constraints`.

## 1.21.0 (2026-09-25)

### Added

- Allow `--set` to add supported project options.
- Add Docker support for running Odoo from workspace sources.

## 1.20.5 (2026-09-25)

### Changed

- Install Restic from the official Docker image instead of APT for compatibility with older Odoo base images.

## 1.20.4 (2026-09-24)

### Documentation

- Reorganize README sections

## 1.20.3 (2026-09-24)

### Documentation

- Reorganize README around Docker and native venv workflows.

## 1.20.2 (2026-09-23)

### Changed

- Configure explicit log rotation for Local Docker Odoo and PostgreSQL services.

## 1.20.1 (2026-09-23)

### Documentation

- Improve README section numbering.

## 1.20.0 (2026-09-23)

### Added

- Generate Local Docker helpers for database and filestore backup and restore.
- Install `restic` in generated Docker images and generate optional Local Docker restic helpers for incremental filestore backup and restore.

## 1.19.10 (2026-09-22)

- Allow `--init-project [ROOT]` to select the workspace root directly.

## 1.19.9 (2026-09-12)

### Changed

- Resolve Docker Python dependencies during image builds instead of workspace generation.

## 1.19.8 (2026-09-11)

### Changed

- Use a pinned official `uv` Docker image in generated Dockerfiles.

## 1.19.7 (2026-09-11)

### Changed

- Regenerate current workspace when `odt-env` is run without arguments.

## 1.19.6 (2026-09-02)

### Documentation

- Update Quick start.

## 1.19.5 (2026-08-31)

### Fixed

- Fix local Docker database configuration.

## 1.19.4 (2026-08-31)

### Fixed

- Fix `--init-project` so workspace artifacts are generated even when no sync, venv, deploy, or bundle options are provided.

## 1.19.3 (2026-08-31)

### Documentation

- Separate Docker and native virtual environment workflows more clearly.

## 1.19.2 (2026-08-31)

### Removed

- Remove `[docker].compose_project_name`, `[docker].db_service` and `[docker].odoo_service` options.

## 1.19.1 (2026-08-28)

### Fixed

- Generate and include `odoo.conf` in the Docker deploy context under `docker/deploy/configs`.

## 1.19.0 (2026-08-27)

### Added

- Add automatic generation of local Docker development artifacts under `docker/local/`.
- Add `--create-docker-deploy` CLI option to generate a self-contained deployment build context under `docker/deploy/`.

### Removed

- Remove the `--build-docker-image` CLI option.
