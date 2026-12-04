# odoo-compose

**Build reproducible Odoo workspaces.**

`odoo-compose`, provided by the `odoo-devops-tools` package, builds and maintains reproducible Odoo workspaces from a single project definition.

A minimal project definition using a local addon directory can look like this:

```ini
[workspace]
root = workspace

[odoo]
version = 19.0

[addons.custom]
path = ${project}/addons
```

With the recommended project layout, `odoo-compose` can provision a workspace (`ROOT`) containing artifacts such as:

```text
ROOT/
├── docker/                 # generated Docker artifacts
├── odoo/                   # Odoo source
├── odoo-addons/            # addon sources
├── odoo-configs/           # generated Odoo configuration
├── odoo-data/              # Odoo data directory
├── odoo-logs/              # runtime logs
├── odoo-backups/           # backups created by CLI commands
├── wheelhouse/             # offline Python wheelhouse
├── venv/                   # Python virtual environment
├── compose.yaml            # Docker Compose file
└── odoo-project.ini        # workspace configuration
```

## Key features

* **Reproducible workspaces** — define and recreate an Odoo workspace from a single INI configuration.
* **Docker workflows** — generate local Docker Compose environments with optional [Mailpit](https://mailpit.axllent.org/) mail testing and self-contained deploy build contexts.
* **Portable workflows** — create verified bundles with sources and Python wheels for reproducible or offline use.
* **Python dependency management** — manage Python versions, virtual environments and requirements.
* **Composable configuration** — combine INI layers, variables, and CLI overrides.
* **Standalone, dependency-free Python script** — run `odoo_compose.py` with the Python standard library alone, or embed the single file in another project.

---

## System requirements

- **git**: https://git-scm.com/install/
- **uv**: https://docs.astral.sh/uv/getting-started/installation/
- **Docker**: https://docs.docker.com/get-docker/ — optional, for Docker workflows.

---

## Installation

Install the CLI with `uv`:

```bash
uv tool install -U odoo-devops-tools
```

Verify the installation:

```bash
odoo-compose --help
```

### Shell autocompletion

`odoo-compose` supports `TAB` completion for Docker and native `venv` subcommands,
options, and filesystem paths. No additional Python dependencies are required.

To enable shell autocompletion, run the commands for your shell:

**Bash**

```bash
echo 'eval "$(odoo-compose completion bash)"' >> ~/.bashrc
```

**Zsh**

```zsh
echo 'eval "$(odoo-compose completion zsh)"' >> ~/.zshrc
```

Zsh's completion system (`compinit`) must be enabled before these lines run.

**Fish**

```fish
mkdir -p ~/.config/fish/completions
odoo-compose completion fish > ~/.config/fish/completions/odoo-compose.fish
```

**PowerShell**

```powershell
if (!(Test-Path -Path $PROFILE)) {
    New-Item -ItemType File -Path $PROFILE -Force | Out-Null
}
Add-Content -Path $PROFILE -Value 'odoo-compose completion powershell | Out-String | Invoke-Expression'
```

Restart your shell or reload its configuration to activate completion. For example,
`odoo-compose docker setup --sy<TAB>` suggests matching options such as `--sync`,
`--sync-odoo`, `--sync-addons`, and `--sync-all`.

## Usage

`odoo-devops-tools` supports two development workflows:

- **Docker workflow (`odoo-compose docker`)** — run Odoo and PostgreSQL with the generated Docker Compose environment.
- **Native development with venv (`odoo-compose venv`)** — run Odoo directly on the host using a generated Python virtual environment.

Every workspace command must specify its workflow explicitly (`docker` or `venv`); no implicit default is used. Both use the same effective workspace configuration, `odoo-project.ini`. `odoo-compose --help`, `odoo-compose --version` and `odoo-compose completion SHELL` remain global.

### Recommended project layout

Keep addon sources and shared configuration under version control, while keeping
generated workspace files and local settings outside version control.

```text
my-project/
├── addons/                    # Custom addons (tracked)
├── third-party/               # Vendored external addons (tracked)
├── neutralize/                # Neutralization scripts (tracked)
├── odoo-project.ini           # Shared configuration (tracked)
├── odoo-project-local.ini     # Optional local overrides (ignored)
├── workspace/                 # Entirely generated, ignored
│   └── odoo-project.ini       # Effective configuration
├── .gitignore
└── README.md
```

The `init` command scaffolds the project for both Docker and Venv workflows;
`setup` creates the workspace. This layout is recommended, not required.
The workflow examples below run from `my-project/`. The source INI declares
`[workspace] root = workspace`, so no workspace argument is needed. Use
`${project}` for project-owned files, independently of the workspace location.

#### Configuration layers

Separating shared configuration (`odoo-project.ini`) from local overrides (`odoo-project-local.ini`) keeps project settings version-controlled while allowing developers to customize their environments independently.

Setup combines the source layers into `workspace/odoo-project.ini`, which runtime commands use. Setup from the repository root reapplies the source INI; include any desired local overrides with `-i odoo-project-local.ini`. Use `setup workspace` to reuse the existing effective configuration.

### Addon sources

Both workflows support the same addon sources. Choose one of the following
approaches for each addon section in `odoo-project.ini`.

#### Local addons (`path`)

Recommended for development: keep custom addons in `addons/` and vendor
external addons into `third-party/` in your project repository. `init` already
configures the custom addon directory.

```ini
[addons.custom]
path = ${project}/addons

[addons.oca-web]
path = ${project}/third-party/oca-web

[addons.oca-helpdesk]
path = ${project}/third-party/oca-helpdesk
```

The local sources are used directly; their versioning and updates are managed
by your project repository, not by `odoo-compose`.

#### External Git repositories (`repo`)

Use Git-managed sources when addons are maintained in separate repositories,
for example by OCA:

```ini
[addons.oca-web]
repo = https://github.com/OCA/web.git
branch = ${odoo:version}

[addons.oca-helpdesk]
repo = https://github.com/OCA/helpdesk.git
branch = ${odoo:version}
```

`setup --sync` clones or updates these sources under `workspace/odoo-addons/`.
An optional `commit` pins a source to a specific revision.

#### Addons from a project Git repository (`repo` + `subdirectory`)

Use this approach when consuming a project repository containing the recommended
layout from another workspace, for example in CI/CD or a separate deployment.
Select the relevant addon directory within the repository:

```ini
[addons.custom]
repo = https://github.com/my-company/my-project.git
branch = main
subdirectory = addons

[addons.oca-web]
repo = https://github.com/my-company/my-project.git
branch = main
subdirectory = third-party/oca-web

[addons.oca-helpdesk]
repo = https://github.com/my-company/my-project.git
branch = main
subdirectory = third-party/oca-helpdesk
```

Each addon section gets its own checkout in `workspace/odoo-addons/`. Unlike
`path`, this uses the selected Git revision rather than the local working tree.

These approaches can be mixed for different addon sources, but each section
uses either `path` or `repo`, never both. Do not register the same modules twice. Only `requirements.txt` directly in each
selected addon directory is collected, if present. See the
[addon source reference](#addonsname) for all supported options.

## 1. Docker workflow

Create the project, provision its workspace and start the Docker Compose environment:

```bash
odoo-compose docker init my-project
cd my-project
odoo-compose docker setup --sync
odoo-compose docker up --build
```

Optionally initialize the Odoo database from the command line instead of through the web interface:

```bash
odoo-compose docker run -i base --without-demo=all --stop-after-init
```

Docker Compose runs both Odoo and PostgreSQL. Odoo is available at http://localhost:8069.

> **Note**
> By default, generated Compose services use `restart: unless-stopped`; to prevent a development stack from automatically starting after a host or Docker restart, run:
> 
> ```bash
> odoo-compose docker setup workspace --set docker:restart=no
> odoo-compose docker up --build
> ```

### 1.1. Adding extra addons

After adding addon sources to `odoo-project.ini` (see [Addon sources](#addon-sources)),
apply the configuration and rebuild the image to include their Python dependencies:

```bash
odoo-compose docker setup --sync
odoo-compose docker up --build
```

Addon directories are bind-mounted into the Odoo container. `--sync` only
synchronizes Git-managed sources.

Install the new modules:

```bash
odoo-compose docker run -i web_notify,helpdesk_mgmt --without-demo=all --stop-after-init
```

For subsequent addon updates:

```bash
odoo-compose docker update
```

### 1.2. Running Odoo from workspace source

By default, the generated Docker workflow runs the Odoo provided by `[docker].base_image`.

Use `odoo_source = workspace` when you need to run Odoo from the workspace source.

For example, update `odoo-project.ini`:

```ini
[odoo]
version = 19.0
repo = git@github.com:my-company/odoo.git
branch = 19.0-custom-odoo

[docker]
odoo_source = workspace
```

Sync the Odoo source and generate the Docker artifacts:

```bash
odoo-compose docker setup --sync
odoo-compose docker up --build
```

The resolved Odoo source is bind-mounted read-only at `/opt/odoo`. The Odoo Python source from the base image is removed while its installed dependencies remain available.

### 1.3. Mail testing with Mailpit

Enable Mailpit in the local Docker workflow when you need to inspect or test email without sending it to a real SMTP server. These `--set` examples update the effective configuration; keep permanent settings in the shared or local INI instead:

```bash
odoo-compose docker setup workspace --set docker:mailpit_enabled=true
odoo-compose docker up
```

Mailpit is available at http://localhost:8025 by default. When running multiple workspaces, override the host web UI port, for example:

```bash
odoo-compose docker setup workspace --set docker:mailpit_enabled=true --set docker:mailpit_webui_port=8026
odoo-compose docker up
```

The generated local Odoo configuration sends outgoing email to `mailpit:1025`. When Mailpit is enabled, local Docker SMTP connection settings (`smtp_server`, `smtp_port`, `smtp_ssl`, `smtp_user`, and `smtp_password`) are intentionally overridden; the deploy configuration keeps the values from `[config]` unchanged.

Mailpit also exposes POP3 inside the Compose network at `mailpit:1110`, using `odoo` / `odoo` credentials. This can be used to test Odoo incoming mail and fetchmail flows by configuring an Odoo Incoming Mail Server with POP3, server `mailpit`, port `1110`, and SSL/TLS disabled.

Mailpit is generated only for the local Docker workflow and is not included in the deploy build context.

### 1.4. Sharing host directories

Use `[docker.share.<name>]` sections in the shared or local INI to expose host directories to the Odoo container as read-write bind mounts:

```ini
[docker.share.exchange]
source = /srv/integration/exchange
target = /mnt/exchange
```

`source` may be an absolute host path or a path relative to the workspace root. `target` must be an absolute path inside the Odoo container.

`odoo-compose` does not create the source directory or change its ownership or permissions; host provisioning or the deployment process must prepare the directory before Docker starts.

Apply the changed configuration and start the services:

```bash
odoo-compose docker setup
odoo-compose docker up
```

### 1.5. Limiting Docker Compose resources

You can optionally set CPU and memory limits for each service in the generated `compose.yaml` using `[docker]` in `odoo-project.ini` (or your local overrides):

```ini
[docker]
odoo_cpus = 2.0
odoo_mem_limit = 4g

db_cpus = 1.0
db_mem_limit = 2g

mailpit_enabled = true
mailpit_cpus = 0.5
mailpit_mem_limit = 256m
```

Each option is independent and optional. If an option is missing or empty, `odoo-compose` omits that limit from the Compose service; no CPU or memory limit is imposed by the generator. CPU values must be positive decimal numbers (such as `0.5` or `2.0`). Memory limits must be positive amounts (such as `256m`, `2g`, or `4g`); zero and negative values are rejected. A memory limit is a hard container limit: exceeding it may cause an out-of-memory termination, so size it for your workload.

Apply the updated resource limits and start the services. No image rebuild is necessary:

```bash
odoo-compose docker setup
odoo-compose docker up
```

### 1.6. Creating a Docker deploy build context

Use `--create-docker-deploy` to generate a self-contained Docker build context for CI/CD, testing, staging, production, or another non-local deployment workflow.

Addon modules are staged into the build context so the resulting image does not depend on bind-mounted workspace sources:

```bash
odoo-compose docker setup workspace --sync --create-docker-deploy
```

With `[docker].odoo_source = workspace`, `--sync` also synchronizes the Odoo source.
This example reuses the effective configuration. To reapply changed source layers, omit the positional `workspace` and include any local overrides.

This additionally creates:

```text
workspace/docker/deploy/
├── Dockerfile
├── .dockerignore
├── addons/
├── odoo/                    # only with odoo_source = workspace
├── requirements/
└── configs/
    └── odoo.conf
```

Addon modules are staged under `workspace/docker/deploy/addons/` and copied into `/mnt/extra-addons/` by the generated Dockerfile.

With `odoo_source = workspace`, the resolved Odoo source is also staged under `workspace/docker/deploy/odoo/` and copied into `/opt/odoo/`, so the deploy image is self-contained.

---

## 2. Native development with venv

In this workflow, Odoo runs directly on the host using a generated Python virtual environment.

Create the project and provision its Odoo source and virtual environment:

```bash
odoo-compose venv init my-project
cd my-project
```

Review the generated `odoo-project.ini`, which includes sample local
PostgreSQL connection settings. Make sure PostgreSQL is running and the
configured database user exists. Keep real credentials in the ignored local INI.

```bash
odoo-compose venv setup --sync --create-venv
odoo-compose venv run
```

Odoo starts in the foreground with `workspace/odoo-configs/odoo-server.conf` and is
available at http://localhost:8069. Press `Ctrl+C` to stop it.

### 2.1. Adding extra addons

After adding addon sources to `odoo-project.ini` (see [Addon sources](#addon-sources)),
apply the configuration and recreate the virtual environment to include their Python dependencies:

```bash
odoo-compose venv setup --sync --create-venv
```

Install the new modules:

```bash
odoo-compose venv run -i web_notify,helpdesk_mgmt
```

For subsequent addon updates:

```bash
odoo-compose venv update
```

The `update` command uses `click-odoo-update` with the workspace Odoo configuration.

### 2.2. Using system Python instead of managed Python

By default, `odoo-compose` uses `uv` to install and manage the requested Python version.

If you already have a suitable system Python installed, you can disable managed Python.

#### 2.2.1. Update the project file

Disable managed Python by adding `python_version = 3.11` and `managed_python = false` to `odoo-project.ini` or `odoo-project-local.ini`.

> **Note**
> Set `python_version` to the Python version you want to use from your local system.
> In the example below, 3.11 is only illustrative.

```ini
[virtualenv]
managed_python = false
python_version = 3.11
```

#### 2.2.2. Update the workspace

After changing the project file, reapply the source layers (including any local overrides):

```bash
odoo-compose venv setup --sync --create-venv
```

This recreates the virtual environment at `workspace/venv` using the system Python.


---

## 3. Managing Python requirements

The `[virtualenv]` section in the shared or local INI controls additional Python dependencies used when provisioning both the native virtual environment and generated Docker images.

Use it to add new packages, pin specific versions, and override packages collected from Odoo or addon directory `requirements.txt` files.

Use:

- `requirements` to add extra packages or pin an explicit version
- `constraints` to restrict dependency versions without installing packages by themselves
- `build_constraints` to restrict build-time dependency versions
- `requirements_ignore` to skip packages that would otherwise be collected from repository requirements files

When a package is listed in `requirements`, `odoo-compose` automatically gives that package priority over the same package name from collected repository requirements and `constraints`. This means you can usually pin a package version just by adding it to `requirements`.

### 3.1. Add or pin packages

Use `requirements` to install additional packages or to force a specific version:

```ini
[virtualenv]
requirements =
  requests==2.32.3
  boto3==1.35.99
```

In this example, both packages are included in the generated dependency set and pinned to the specified versions.

### 3.2. Constrain dependency versions

Use `constraints` to restrict versions selected by the dependency resolver without adding those packages to the installation set:

```ini
[virtualenv]
constraints =
  urllib3<2
  lxml<6
```

A constraint only applies when the package is required by another dependency. If the same package is listed explicitly in `requirements`, the explicit requirement takes priority.

### 3.3. Override a package with a different one

If you want to replace a package with a different distribution name, add the replacement to `requirements` and skip the original package with `requirements_ignore`.

Example:

```ini
[virtualenv]
requirements =
  psycopg2-binary==2.9.9
requirements_ignore =
  psycopg2
```

In this example, `odoo-compose` installs `psycopg2-binary==2.9.9` and skips `psycopg2` when collecting repository requirements.

After changing dependency settings, reapply the shared INI (and any local layers)
and rebuild dependencies:

```bash
# Docker
odoo-compose docker setup --sync
odoo-compose docker up --build

# Native (stop Odoo first)
odoo-compose venv setup --sync --create-venv
```

---

## 4. Creating portable workspace bundles

Portable bundles are useful when you want to prepare an Odoo workspace on an internet-connected machine and reproduce it on another compatible machine without cloning repositories or downloading Python packages again.

A portable workspace bundle is a ZIP archive containing:

```text
odoo/
odoo-addons/
wheelhouse/
manifest.json
odoo-project.ini
```

The bundle does not contain the virtual environment, database data, logs, backups, generated configuration files, Docker artifacts, Git metadata, neutralization scripts, or provisioning history. Supply any configured neutralization directories separately when importing a bundle.

Those machine-specific outputs are recreated on the target machine.

### 4.1. Create a bundle on the build machine

On an internet-connected build machine, sync the sources, build the wheelhouse and create the bundle. Include any local INI layers you need.

```bash
odoo-compose venv setup --sync --create-venv --create-bundle
```

When no output path is supplied, the bundle is written to:

```text
workspace/bundles/workspace-bundle.zip
```

You can also select an explicit output file:

```bash
odoo-compose venv setup --sync --create-venv --create-bundle ./workspace/bundles/odoo18-production-bundle.zip
```

#### 4.1.1. Including uncommitted changes

By default, bundle creation stops when a bundled Git repository has uncommitted changes.

To intentionally include those changes in the bundle, use:

```bash
odoo-compose venv setup --sync --create-venv --create-bundle --allow-dirty-bundle
```

### 4.2. Create the workspace on the target machine

Copy the ZIP to the target machine and import it into an empty workspace directory (the original project repository is not required):

```bash
odoo-compose venv setup --create-from-bundle ./odoo18-production-bundle.zip \
  -r workspace \
  --set config:db_host=127.0.0.1 \
  --set config:db_name=odoo \
  --set config:db_user=odoo \
  --set config:db_password=odoo
```

The import operation:

1. verifies the bundle format, platform, and CPU architecture;
2. rejects unsafe ZIP paths, duplicate entries, and symbolic links;
3. verifies every bundled file using its size and SHA-256 checksum;
4. extracts Odoo, addons, the sanitized project INI, and the wheelhouse;
5. recreates `workspace/venv` strictly from the bundled wheelhouse;
6. regenerates workspace configuration files.

`ROOT` must be empty. If `--root` is omitted, the current working directory is used and must be empty. The imported manifest is saved as `ROOT/.odt-env/imported-bundle-manifest.json`.

> **Compatibility note**
> A wheelhouse is platform- and architecture-dependent. Create and import a bundle on compatible systems, for example Linux x86-64 to Linux x86-64. The target machine must have `uv` and access to the configured Python version. When `[virtualenv].managed_python = true`, `uv` may still need network access if that Python interpreter is not already installed or cached. For a fully disconnected target, install the required Python interpreter beforehand or use `managed_python = false`.

### 4.3. Manual wheelhouse workflow

Alternatively, copy the whole project (including the ignored workspace and local addon directories) and recreate the virtual environment from the copied project root:

```bash
odoo-compose venv setup --create-venv-from-wheelhouse
```

Reapply the shared INI (and any desired local overrides) so absolute paths are recalculated for the new location. This recreates `workspace/venv`, skips dependency compilation and wheelhouse building, and installs strictly from the existing `workspace/wheelhouse/` and `all-requirements.lock.txt`.

---

## Standalone and embedded usage

The core CLI is intentionally implemented in a **single Python file**, `odoo_devops_tools/odoo_compose.py`, using **only the Python standard library**. You can copy that file into another project and run it directly, without installing the `odoo-devops-tools` Python package or any third-party Python libraries.

For example, in a standalone project (the recommended layout is not required), copy `odoo_compose.py` alongside `odoo-project.ini`:

```text
my-project/
├── odoo_compose.py
└── odoo-project.ini
```

Then run the Docker workflow from the project directory:

```bash
python odoo_compose.py docker setup odoo-project.ini --sync
python odoo_compose.py docker up --build
```

For the native venv workflow, choose the `venv` prefix:

```bash
python odoo_compose.py venv setup odoo-project.ini --sync --create-venv
python odoo_compose.py venv run
```

---

## Runtime lifecycle

Use the same lifecycle commands with either workflow from the project root after provisioning the workspace with `setup`:

```bash
# Docker: generate Docker config and start the Compose stack
odoo-compose docker up --build
odoo-compose docker status
odoo-compose docker down

# Native: generate config and start Odoo in the background
odoo-compose venv up
odoo-compose venv status
odoo-compose venv down
```

`odoo-compose docker up` regenerates local workspace artifacts and then runs the equivalent of `docker compose up -d --wait`.

`odoo-compose docker up --build` additionally builds the images (`docker compose up -d --build --wait`).

Container orchestration remains with Docker Compose, and its CLI can still be used directly for advanced or service-specific operations.

`up` requires an existing `odoo-project.ini`. It regenerates local configuration without fetching Git repositories or recreating virtualenvs.

---

## Commands

`odoo-compose docker` operates on Docker workspaces; `odoo-compose venv` operates on native Python virtualenv workspaces. Both use `ROOT/odoo-project.ini` by default, but generate their own workflow artifacts.

Running `odoo-compose` without arguments displays help. Use `odoo-compose docker <command> --help` or `odoo-compose venv <command> --help` for command-specific help.

Workspace commands with `[ROOT|INI]` accept an existing directory or local INI (`setup` also accepts remote INI sources). If omitted, the primary INI is `odoo-project.ini` in the current or explicitly selected directory. ROOT precedence is `--root`, positional directory, `[workspace] root` in the primary local INI, then the local INI directory or current directory. Two explicit directory arguments must agree. Missing configuration is an error, except for bundle import and last-run inspection. Runtime commands follow a declared ROOT to its effective INI; `setup` reapplies the source.

For example, `odoo-compose venv run workspace`, `odoo-compose venv run workspace/odoo-project.ini` and `odoo-compose venv run -r workspace` are equivalent. Backup, restore and Restic commands keep their own positional arguments; `-r / --root` overrides workspace selection. Put the positional directory or INI before forwarded Odoo options; use `--` before conflicting options.

Explicit CLI file and directory paths are relative to the current working directory (CWD). Default backup, bundle and preview destinations remain inside workspace ROOT. INI paths follow their configuration context; arguments forwarded to Odoo or Restic are not rewritten.

Unless otherwise noted, the command reference examples run directly from workspace ROOT.

### Overview

<dl class="cli-reference">
<dt><a href="#init"><code>init</code></a></dt>
<dd><p>Create a project repository template without provisioning.</p></dd>

<dt><a href="#setup"><code>setup</code></a></dt>
<dd><p>Create or update a workspace, optionally synchronizing sources and generating artifacts.</p></dd>

<dt><a href="#up"><code>up</code></a></dt>
<dd><p>Regenerate workspace artifacts and start Odoo in the background.</p></dd>

<dt><a href="#down"><code>down</code></a></dt>
<dd><p>Stop the runtime without deleting data.</p></dd>

<dt><a href="#status"><code>status</code></a></dt>
<dd><p>Show the current runtime state.</p></dd>

<dt><a href="#run"><code>run</code></a></dt>
<dd><p>Run Odoo with additional arguments.</p></dd>

<dt><a href="#shell"><code>shell</code></a></dt>
<dd><p>Open an Odoo shell.</p></dd>

<dt><a href="#update"><code>update</code></a></dt>
<dd><p>Update installed Odoo modules.</p></dd>

<dt><a href="#test"><code>test</code></a></dt>
<dd><p>Run Odoo tests.</p></dd>

<dt><a href="#backup-db"><code>backup-db</code></a></dt>
<dd><p>Create a PostgreSQL dump.</p></dd>

<dt><a href="#restore-db"><code>restore-db</code></a></dt>
<dd><p>Restore a PostgreSQL dump.</p></dd>

<dt><a href="#backup-filestore"><code>backup-filestore</code></a></dt>
<dd><p>Archive the database filestore.</p></dd>

<dt><a href="#restore-filestore"><code>restore-filestore</code></a></dt>
<dd><p>Restore a filestore archive.</p></dd>

<dt><a href="#restic"><code>restic</code></a></dt>
<dd><p>Run a Restic subcommand.</p></dd>

<dt><a href="#backup-filestore-restic"><code>backup-filestore-restic</code></a></dt>
<dd><p>Snapshot a filestore with Restic.</p></dd>

<dt><a href="#restore-filestore-restic"><code>restore-filestore-restic</code></a></dt>
<dd><p>Restore a filestore from Restic.</p></dd>

<dt><a href="#neutralize"><code>neutralize</code></a></dt>
<dd><p>Neutralize a restored database and run optional SQL.</p></dd>

<dt><a href="#completion"><code>completion</code></a></dt>
<dd><p>Generate terminal completion definitions.</p></dd>
</dl>

### `init`

Create a project repository template, including custom and vendored addon
directories, a shared INI, neutralization directory, `.gitignore` and README.

Both workflows use the same [recommended project layout](#recommended-project-layout).

`init` only writes the project template; the workspace is created by `setup`. It does not initialize Git, fetch
sources, create a virtualenv, or start services.

Existing directories are allowed, but initialization fails before writing if any of the generated files already exist. Existing files are never overwritten.

Customize the shared INI with `--set` and `--extra-var`. Keep real credentials in the ignored local INI. Follow the generated README to provision the workspace.

**Usage**

```text
odoo-compose venv init [DIRECTORY] [OPTIONS]
odoo-compose docker init [DIRECTORY] [OPTIONS]
```

**Arguments**

<dl class="cli-reference">
<dt><code>DIRECTORY</code></dt>
<dd><p>Project directory (default: current directory).</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-e</code>, <code>--extra-var</code> <i>KEY=VALUE</i></dt>
<dd><p>Override or inject a <code>[vars]</code> value in the generated shared INI; repeatable.</p></dd>

<dt><code>-S</code>, <code>--set</code> <i>SECTION:KEY=VALUE</i></dt>
<dd><p>Override or create supported settings in the generated shared INI; repeatable. Uses the same options as <code>setup</code>.</p></dd>
</dl>

**Examples**

```bash
# Docker workflow:
odoo-compose docker init my_odoo20_project --set odoo:version=20.0
cd my_odoo20_project
odoo-compose docker setup --sync
odoo-compose docker up --build

# Native workflow (from the original directory):
odoo-compose venv init my_odoo19_project --set odoo:version=19.0
cd my_odoo19_project
odoo-compose venv setup --sync --create-venv
odoo-compose venv run
```

### `setup`

Create or update an Odoo workspace. With an explicit INI source, `setup` materializes the effective configuration in `ROOT/odoo-project.ini` for both workflows. A positional workspace directory uses its existing effective INI. Without a positional source, setup loads `odoo-project.ini` in the current or explicitly selected directory; if it declares a separate ROOT, setup applies it as the source. Missing configuration is an error. Bundle import and last-run inspection do not require an existing INI.

**Usage**

```text
odoo-compose docker setup [ROOT|INI] [OPTIONS]
odoo-compose venv setup [ROOT|INI] [OPTIONS]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory, local project INI file, Git-based INI source, or URL. A directory uses its existing <code>odoo-project.ini</code>. An omitted argument loads the default INI (see <a href="#commands">workspace selection</a>). A local source outside the effective configuration path is preserved.
<br><br>Git source syntax: `git+REPO_URL//PATH/TO/PROJECT.ini?ref=REF`.
</p></dd>

</dl>

**Options**

**Paths and configuration**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Workspace root (created if needed when provisioning from an explicit INI or bundle). Defaults to the positional workspace, <code>[workspace] root</code> in the primary local INI, its directory or the current directory.</p></dd>

<dt><code>-i</code>, <code>--include</code> <i>INI</i></dt>
<dd><p>Include another INI layer; repeatable, with later layers taking precedence. The primary INI is the first layer; include layers cannot change ROOT.</p></dd>

<dt><code>-e</code>, <code>--extra-var</code> <i>KEY=VALUE</i></dt>
<dd><p>Override or inject a <code>[vars]</code> value; repeatable.</p></dd>

<dt><code>-S</code>, <code>--set</code> <i>SECTION:KEY=VALUE</i></dt>
<dd><p>Override or create supported project settings; repeatable. Structured sections accept documented keys; <code>[config]</code> accepts standard Odoo options except <code>addons_path</code>.</p></dd>

<dt><code>--no-configs</code></dt>
<dd><p>Skip generating config files (Venv workflow).</p></dd>

<dt><code>--no-data-dir</code></dt>
<dd><p>Skip creation of the Odoo data directory.</p></dd>

<dt><code>--no-provisioning-log</code></dt>
<dd><p>Do not write provisioning metadata under <code>ROOT/.odt-env/</code>.</p></dd>

<dt><code>--show-last-run</code></dt>
<dd><p>Show <code>ROOT/.odt-env/last-provisioning.json</code> and exit without provisioning.</p></dd>

</dl>

**Repository synchronization**

<dl class="cli-reference">
<dt><code>--sync</code></dt>
<dd><p>Automatically synchronize only the Git sources used by the selected workflow. In Docker, Odoo is synced only with <code>[docker].odoo_source = workspace</code>; in Venv, Git-managed Odoo is synced. Both workflows sync configured Git addons.</p></dd>

<dt><code>--sync-odoo</code></dt>
<dd><p>Sync Git-managed Odoo sources; reuse <code>[odoo].path</code> without Git sync when a local path is configured.</p></dd>

<dt><code>--sync-addons</code></dt>
<dd><p>Sync Git-managed addons into <code>ROOT/odoo-addons/</code>.</p></dd>

<dt><code>--sync-all</code></dt>
<dd><p>Explicitly select both Odoo and addon sources, regardless of the selected workflow. Unlike <code>--sync</code>, this can fetch Odoo sources even when Docker runs Odoo from the base image.</p></dd>

> **Note:**
> Repository sync aborts if a target Git repository has uncommitted changes **or a local branch contains commits absent from the remote branch**. Commit/stash uncommitted changes or push/reconcile unpublished commits before syncing.

</dl>

**Virtualenv and bundles**

<dl class="cli-reference">
<dt><code>--create-venv</code></dt>
<dd><p>Explicitly create or recreate <code>ROOT/venv</code> and refresh the wheelhouse. Without a virtualenv-provisioning option, the environment is not recreated.</p></dd>

<dt><code>--create-venv-from-wheelhouse</code></dt>
<dd><p>Recreate <code>ROOT/venv</code> offline from <code>ROOT/wheelhouse/</code> and <code>all-requirements.lock.txt</code>, without compiling dependencies or rebuilding the wheelhouse.</p></dd>

<dt><code>--clear-pip-wheel-cache</code></dt>
<dd><p>Remove all items from pip's wheel cache.</p></dd>

<dt><code>--create-bundle</code> <i>[BUNDLE]</i></dt>
<dd><p>Create a verified portable ZIP containing sources, a sanitized project INI and the wheelhouse. Default output: <code>ROOT/bundles/ROOT-NAME-bundle.zip</code>. Explicit relative paths are resolved from the current directory.</p></dd>

<dt><code>--allow-dirty-bundle</code></dt>
<dd><p>Allow bundle creation from repositories with uncommitted changes; otherwise dirty repositories abort the operation.</p></dd>

<dt><code>--create-from-bundle</code> <i>BUNDLE</i></dt>
<dd><p>Verify and import a bundle into an empty <code>ROOT</code> and recreate the virtualenv from its wheelhouse. Does not generate Docker artifacts and cannot be combined with <code>--create-docker-deploy</code>.</p></dd>

</dl>

**Docker generation**

<dl class="cli-reference">
<dt><code>--create-docker-deploy</code></dt>
<dd><p>Generate a self-contained deployment build context under <code>ROOT/docker/deploy/</code>.</p></dd>

</dl>

**Examples**

```bash
# Docker workflow (from the project root):
odoo-compose docker setup odoo-project.ini -r ./odoo19
odoo-compose docker setup odoo-project.ini -r ./odoo18 --set odoo:version=18.0
odoo-compose docker setup 'https://github.com/lck/odoo-devops-tools/blob/main/examples/odoo-project.ini' -r workspace

# Native workflow (from the project root):
odoo-compose venv setup odoo-project.ini -r ./odoo19 --sync --create-venv
odoo-compose venv setup odoo-project.ini -r ./odoo18 --set odoo:version=18.0 --sync-all --create-venv
odoo-compose venv setup 'https://github.com/lck/odoo-devops-tools/blob/main/examples/odoo-project.ini' -r workspace
```

### `up`

Prepare and start the selected workspace. Requires an existing `odoo-project.ini`.

- `docker up` regenerates the local Docker build context, Odoo config and `compose.yaml`, then starts services with Docker Compose.
- `venv up` regenerates its configuration and starts Odoo in the background using the existing virtualenv.

Neither variant automatically synchronizes repositories.

**Usage**

```text
odoo-compose docker up [ROOT|INI] [-r ROOT] [--build] [--recreate]
odoo-compose venv up [ROOT|INI] [-r ROOT]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#commands">workspace selection</a>).</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Select an existing workspace (overrides <code>[workspace] root</code> in the primary local INI).</p></dd>

<dt><code>--build</code></dt>
<dd><p>Build Docker images before starting the services (Docker only).</p></dd>

<dt><code>--recreate</code></dt>
<dd><p>Force recreation of the Odoo container, without forcing recreation of the database container (Docker only).</p></dd>
</dl>

### `down`

Stop the selected workspace, preserving data.

- `docker down` delegates to `docker compose down` **without** `--volumes`.
- `venv down` gracefully stops only the verified Odoo process created by `odoo-compose venv up`.

**Usage**

```text
odoo-compose docker down [ROOT|INI] [-r ROOT]
odoo-compose venv down [ROOT|INI] [-r ROOT]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#commands">workspace selection</a>).</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Select an existing workspace (overrides <code>[workspace] root</code> in the primary local INI).</p></dd>
</dl>

### `status`

Show runtime status without provisioning or changing the workspace.

- `docker status` displays the Docker Compose service table.
- `venv status` reports the tracked Odoo PID and whether the process is still running.

**Usage**

```text
odoo-compose docker status [ROOT|INI] [-r ROOT]
odoo-compose venv status [ROOT|INI] [-r ROOT]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#commands">workspace selection</a>).</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Select an existing workspace (overrides <code>[workspace] root</code> in the primary local INI).</p></dd>
</dl>

### `run`

Run Odoo directly from the selected workspace.

- `docker run` uses a one-off container
- `venv run` uses the existing virtualenv and generated `odoo-server.conf`.

**Usage**

```text
odoo-compose docker run [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
odoo-compose venv run [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#commands">workspace selection</a>).</p></dd>

<dt><code>ODOO_ARGS...</code></dt>
<dd><p>Additional options forwarded to Odoo.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

</dl>

**Examples**

```bash
# Docker workflow:
odoo-compose docker run -i base --stop-after-init

# Native workflow:
odoo-compose venv run -i base --stop-after-init
```

### `shell`

Open an interactive Odoo shell.

- `docker shell` uses a one-off container.
- `venv shell` uses the existing virtualenv.

**Usage**

```text
odoo-compose docker shell [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
odoo-compose venv shell [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#commands">workspace selection</a>).</p></dd>

<dt><code>ODOO_ARGS...</code></dt>
<dd><p>Additional options forwarded to Odoo.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

</dl>

### `update`

Update installed Odoo addons through `click-odoo-update`.

**Usage**

```text
odoo-compose docker update [ROOT|INI] [-r ROOT] [--all] [ODOO_ARGS...]
odoo-compose venv update [ROOT|INI] [-r ROOT] [--all] [ODOO_ARGS...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#commands">workspace selection</a>).</p></dd>

<dt><code>ODOO_ARGS...</code></dt>
<dd><p>Additional arguments forwarded to <code>click-odoo-update</code>.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

<dt><code>--all</code></dt>
<dd><p>Invoke <code>click-odoo-update --update-all</code>.</p></dd>

</dl>

### `test`

Run Odoo with `--test-enable --stop-after-init` in either workflow.

**Usage**

```text
odoo-compose docker test [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
odoo-compose venv test [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#commands">workspace selection</a>).</p></dd>

<dt><code>ODOO_ARGS...</code></dt>
<dd><p>Odoo options, such as modules and test tags.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

</dl>

**Examples**

```bash
# Docker workflow:
odoo-compose docker test -i sale --test-tags /sale

# Native workflow:
odoo-compose venv test -i sale --test-tags /sale
```

> **Docker note:** Set `ODOO_DOCKER_SUDO=1` on Linux if Docker requires `sudo`.

### `backup-db`

Create a PostgreSQL custom-format database dump.

**Usage**

```text
odoo-compose docker backup-db [-r ROOT] [OUTPUT]
odoo-compose venv backup-db [-r ROOT] [OUTPUT]
```

**Arguments**

<dl class="cli-reference">
<dt><code>OUTPUT</code></dt>
<dd><p>Optional destination relative to the current directory; defaults to <code>ROOT/odoo-backups/&lt;database&gt;_&lt;timestamp&gt;.dump</code>.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

</dl>

**Examples**

```bash
# Docker workflow:
odoo-compose docker backup-db

# Docker with sudo:
export ODOO_DOCKER_SUDO=1
odoo-compose docker backup-db

# Native workflow: select a specific version of the PostgreSQL client tools:
export POSTGRES_BIN=/usr/lib/postgresql/16/bin
odoo-compose venv backup-db
```

### `restore-db`

Restore a PostgreSQL custom-format dump. Stop Odoo before restoring its active database.

An existing target database is never replaced without `--force`. Restore and the default identity reset use only PostgreSQL, so they can run before updating Odoo modules. Neutralization is a separate operation.

**Usage**

```text
odoo-compose docker restore-db [-r ROOT] [--force] [--copy|--move] BACKUP.dump
odoo-compose venv restore-db [-r ROOT] [--force] [--copy|--move] BACKUP.dump
```

**Arguments**

<dl class="cli-reference">
<dt><code>BACKUP.dump</code></dt>
<dd><p>Path to the PostgreSQL dump to restore, relative to the current directory.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

<dt><code>--force</code></dt>
<dd><p>Allow replacing an existing target database.</p></dd>

<dt><code>--copy</code></dt>
<dd><p>Regenerate Odoo database identity, reset the standard Odoo configuration parameters and selected enterprise metadata using SQL (default).</p></dd>

<dt><code>--move</code></dt>
<dd><p>Preserve the restored database's original identity.</p></dd>

</dl>

**Examples**

```bash
# Docker workflow:
odoo-compose docker restore-db ./odoo-backups/pre-upgrade.dump
odoo-compose docker restore-db --force --copy ./odoo-backups/pre-upgrade.dump
odoo-compose docker restore-db --move ./odoo-backups/pre-upgrade.dump

# Native workflow: select a specific version of the PostgreSQL client tools:
export POSTGRES_BIN=/usr/lib/postgresql/16/bin
odoo-compose venv restore-db ./odoo-backups/pre-upgrade.dump
odoo-compose venv restore-db --force --copy ./odoo-backups/pre-upgrade.dump
odoo-compose venv restore-db --move ./odoo-backups/pre-upgrade.dump
```

### `backup-filestore`

Archive the selected database's filestore as a `.tar.gz` file.

**Usage**

```text
odoo-compose docker backup-filestore [-r ROOT] [OUTPUT]
odoo-compose venv backup-filestore [-r ROOT] [OUTPUT]
```

**Arguments**

<dl class="cli-reference">
<dt><code>OUTPUT</code></dt>
<dd><p>Optional archive destination relative to the current directory; defaults to <code>ROOT/odoo-backups/&lt;database&gt;_&lt;timestamp&gt;_filestore.tar.gz</code>.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

</dl>

### `restore-filestore`

Restore the selected database's filestore from a `.tar.gz` archive. Stop Odoo before restoring an active filestore.

**Usage**

```text
odoo-compose docker restore-filestore [-r ROOT] [--force] FILESTORE.tar.gz
odoo-compose venv restore-filestore [-r ROOT] [--force] FILESTORE.tar.gz
```

**Arguments**

<dl class="cli-reference">
<dt><code>FILESTORE.tar.gz</code></dt>
<dd><p>Filestore archive to restore, relative to the current directory.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

<dt><code>--force</code></dt>
<dd><p>Allow replacing an existing filestore.</p></dd>

</dl>

### `restic`

Run Restic against the configured repository. Restic supports incremental filestore snapshots and deduplication.

Local `RESTIC_REPOSITORY` paths (including `local:` repositories) and `RESTIC_PASSWORD_FILE` are resolved relative to CWD before execution. Remote repository URLs are passed through unchanged. In the native workflow, explicit `RESTIC_BIN` paths and the `POSTGRES_BIN` directory are also relative to CWD; when unset, the corresponding tools are found through `PATH`. Forwarded Restic arguments retain their original meaning in the external process (workspace ROOT for Venv, container context for Docker).

**Usage**

```text
odoo-compose docker restic [-r ROOT] RESTIC_COMMAND [ARGS...]
odoo-compose venv restic [-r ROOT] RESTIC_COMMAND [ARGS...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>RESTIC_COMMAND</code></dt>
<dd><p>Restic subcommand, such as <code>init</code>, <code>snapshots</code> or <code>check</code>.</p></dd>

<dt><code>ARGS...</code></dt>
<dd><p>Additional Restic arguments.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

</dl>

**Examples**

```bash
export RESTIC_REPOSITORY=/srv/restic/odoo
export RESTIC_PASSWORD_FILE=/etc/restic/odoo-password

# Docker workflow:
odoo-compose docker restic init
odoo-compose docker restic snapshots
odoo-compose docker restic check

# Native workflow: select a specific version of the Restic executable
export RESTIC_BIN=/opt/restic/restic
odoo-compose venv restic init
odoo-compose venv restic snapshots
odoo-compose venv restic check
```

### `backup-filestore-restic`

Back up the selected database's filestore as a Restic snapshot.

Snapshots are tagged `odoo`, `filestore` and `db:<database>`. Set `RESTIC_BACKUP_ID` for an additional `backup-id:<value>` tag; `RESTIC_HOST` overrides the default host used to group snapshots.

**Usage**

```text
odoo-compose docker backup-filestore-restic [-r ROOT] [RESTIC_ARGS...]
odoo-compose venv backup-filestore-restic [-r ROOT] [RESTIC_ARGS...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>RESTIC_ARGS...</code></dt>
<dd><p>Additional Restic backup arguments.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

</dl>

**Examples**

```bash
# Docker workflow:
odoo-compose docker backup-filestore-restic

# Native workflow: select a specific version of the Restic executable
export RESTIC_BIN=/opt/restic/restic
odoo-compose venv backup-filestore-restic
```

### `restore-filestore-restic`

Restore the selected database's filestore from a Restic snapshot. Stop Odoo before restoring an active filestore.

**Usage**

```text
odoo-compose docker restore-filestore-restic [-r ROOT] [--force] [SNAPSHOT]
odoo-compose venv restore-filestore-restic [-r ROOT] [--force] [SNAPSHOT]
```

**Arguments**

<dl class="cli-reference">
<dt><code>SNAPSHOT</code></dt>
<dd><p>Snapshot to restore, such as <code>latest</code> or a snapshot ID.</p></dd>

</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

<dt><code>--force</code></dt>
<dd><p>Allow restoring over an existing filestore.</p></dd>

</dl>

**Examples**

```bash
# Docker workflow:
odoo-compose docker restore-filestore-restic --force latest

# Native workflow:
odoo-compose venv restore-filestore-restic --force latest
```

Set `RESTIC_SOURCE_DB_NAME` to restore a snapshot belonging to another database. When selecting `latest`, snapshot lookup also filters by host and the original filestore path.

### `neutralize`

Neutralize a restored production database for development or testing, then execute optional workspace neutralization scripts.

For **Odoo 16.0+**, the command uses Odoo's built-in neutralization.

For **Odoo 13.0–15.0**, it uses compatibility neutralization of scheduled actions and outgoing/incoming mail servers.

**Usage**

```text
odoo-compose docker neutralize [ROOT|INI] [-r ROOT] [--dry-run [OUTPUT_DIR]]
odoo-compose venv neutralize [ROOT|INI] [-r ROOT] [--dry-run [OUTPUT_DIR]]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#commands">workspace selection</a>).</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>

<dt><code>--dry-run</code> <i>[OUTPUT_DIR]</i></dt>
<dd><p>Preview interpolated custom SQL without connecting to Odoo, Docker or PostgreSQL; explicit output directory relative to the current directory (default: <code>ROOT/.odt-env/neutralize-preview/</code>).</p></dd>

</dl>

**Examples**

```bash
# Docker workflow:
odoo-compose docker neutralize
odoo-compose docker neutralize --dry-run
odoo-compose docker neutralize --dry-run ./preview-sql

# Native workflow:
odoo-compose venv neutralize
odoo-compose venv neutralize --dry-run
odoo-compose venv neutralize --dry-run ./preview-sql
```

#### Workspace neutralization scripts

After standard neutralization, the command executes optional custom SQL scripts. With the recommended layout, `init` configures `paths = ${project}/neutralize`, keeping the scripts in the project repository:

```text
neutralize/
├── 01-delete-fetchmail-servers.sql
├── 02-disable-outgoing-mail-servers.sql
└── 03-set-ir-config-params.sql
```

To use different or multiple directories, configure `[neutralize]` in the shared INI and reapply it:

```ini
[neutralize]
paths =
    ${project}/neutralize/common
    ${project}/neutralize/testing
```

If `paths` is omitted, the fallback is `ROOT/neutralize/`. Directories are processed in the listed order, with SQL files sorted by filename within each directory (no recursion). All explicitly configured directories must exist before neutralization starts. If the default directory is missing, or `paths` is explicitly empty, only standard/legacy neutralization runs. Execution stops at the first SQL error.

With multiple directories, `--dry-run` prefixes preview filenames with sequence numbers to preserve execution order and avoid name collisions. Use an empty output directory for a fresh preview.

Neutralization scripts accept `${section:option}` references to the current project INI, including `[vars]` references.
Each reference is inserted as a **quoted PostgreSQL text literal**—do **not** surround it with SQL quotes.

In `odoo-project.ini` (or the local INI):

```ini
[vars]
base_url = https://staging.example.com
```

In the project repository's `neutralize/03-set-ir-config-params.sql`:

```sql
INSERT INTO ir_config_parameter (key, value)
VALUES ('web.base.url', ${vars:base_url})
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
```

Reapply the INI layers before running neutralization. Use `\${section:option}` to include the reference literally. Paired backslashes before `${...}` produce literal backslashes; `$` and `$$` are unchanged.

#### Restore, update and neutralize

Neutralization is a separate step after restoring the database and filestore. The following examples run from the project repository root, with backups stored in the workspace:

```bash
# Docker workflow:
docker compose -f workspace/compose.yaml stop odoo
odoo-compose docker restore-db --copy workspace/odoo-backups/production.dump
odoo-compose docker restore-filestore workspace/odoo-backups/production-filestore.tar.gz
odoo-compose docker update --all
odoo-compose docker neutralize
docker compose -f workspace/compose.yaml up -d odoo

# Native workflow:
odoo-compose venv restore-db --copy workspace/odoo-backups/production.dump
odoo-compose venv restore-filestore workspace/odoo-backups/production-filestore.tar.gz
odoo-compose venv update --all
odoo-compose venv neutralize
```

The Docker example targets `workspace/compose.yaml` explicitly: only the Odoo service is stopped and restarted, while PostgreSQL remains available for the restore operations.

### `completion`

Generate shell-completion definitions. See [Shell autocompletion](#shell-autocompletion) under Installation for activation instructions.

**Usage**

```text
odoo-compose completion {bash|zsh|fish|powershell}
```

**Arguments**

<dl class="cli-reference">
<dt><code>bash</code>, <code>zsh</code>, <code>fish</code>, <code>powershell</code></dt>
<dd><p>Shell format to generate.</p></dd>

</dl>

---

## Project file reference

The `odoo-compose` project file is an INI file that describes the Odoo workspace to create.

At minimum, the project file must contain this section:

- `[odoo]`

The following sections are supported:

- `[workspace]` — optional workspace location in a primary local INI
- `[vars]` — optional reusable variables for INI interpolation
- `[virtualenv]` — optional Python and dependency settings
- `[odoo]` — required Odoo source settings
- `[addons.<name>]` — optional addon sources
- `[docker]` — optional Docker workflow/deploy generation settings
- `[docker.share.<name>]` — optional host-directory shares mounted into the Odoo container
- `[neutralize]` — optional custom neutralization script directories
- `[config]` — optional Odoo server configuration values

### General rules

- The project file can have any filename when passed explicitly as an existing file. Both workflows materialize explicit local and remote INI sources and merged include layers as `ROOT/odoo-project.ini`. Without an explicit source, `setup` requires an existing default INI in the current or selected directory (except bundle import and last-run inspection). No default INI is generated; use `init` to generate a shared INI. See [Configuration layers](#configuration-layers).
- INI interpolation is supported, so values such as `${odoo:version}` can be reused across sections.
- Use `\${section:key}` or `\${project}` for literal references.
- Multiple INI layers can be composed with `-i/--include`. Later layers override earlier layers; multi-line values are replaced as whole option values, not appended.
- The optional `[vars]` section is useful for reusable values referenced as `${vars:name}`.
- Values from `[vars]` can be overridden or injected from the CLI with `-e name=value` / `--extra-var name=value`.
- Supported project options can be set or overridden directly with `-S section:key=value` / `--set section:key=value`, even when the section or option is omitted from the INI file. Structured sections accept only their documented keys.
- Multi-line values are used for lists such as `requirements`, `constraints`, `build_constraints`, `requirements_ignore`, and `paths`.

### Built-in path variables

The following reserved variables expand to absolute host paths:

| Variable | Meaning |
| --- | --- |
| `${workspace}` | Selected workspace ROOT, including any CLI override |
| `${project}` | Directory containing the primary local INI (unavailable for a remote primary INI) |
| `${cwd}` | Current working directory at invocation |

Use them in INI values, include layers, `--set` and `--extra-var` (quote
references to prevent shell expansion). Setup fixes these paths in the effective
INI and lists the variable values in its summary. Normal INI interpolation
remains supported; if source and effective INI are the same file, built-in
references in that file are materialized in place.
Reapply the source configuration to recalculate the paths after moving a
project or workspace. Absolute external paths are not automatically relocated
in portable bundles. Use `${project}` or `${cwd}` in `[workspace] root`, but
not `${workspace}` because ROOT has not been determined yet.

```ini
[addons.custom]
path = ${project}/addons

[neutralize]
paths = ${project}/neutralize

# Native (Venv) data directory:
[config]
data_dir = ${workspace}/odoo-data
```

### `[workspace]`

```ini
[workspace]
root = workspace
```

`root` is an optional absolute path or a path relative to the primary local INI. Other relative configuration paths remain relative to workspace ROOT. Explicit CLI directory selection takes precedence; include layers, remote sources and subsequently loaded effective INIs cannot redirect ROOT. The section is omitted when generating a separate effective INI. If source and effective INI are the same file, the section is preserved. An INI opened as the primary source can declare ROOT; explicitly selecting a workspace directory prevents redirection. Use `--root` to override the workspace location; `[workspace]` is not a `--set` target.

### `[vars]`

This section is optional.

Use it for reusable values that you want to interpolate in other sections.

A major advantage of `[vars]` is that its values can also be overridden directly from the CLI with `-e KEY=VALUE` / `--extra-var KEY=VALUE`. This makes it easy to keep a single project file and adjust things like Odoo version, branch, commit, or database name per run without editing the file.

Example:

```ini
[vars]
branch = 18.0
db = odoo

[odoo]
version = 18.0
branch = ${vars:branch}

[config]
db_name = ${vars:db}
db_user = odoo
db_password = odoo
```

CLI override example:

```bash
odoo-compose venv setup odoo-project.ini --sync-all --create-venv -e branch=dev -e db=odoo_dev
```

### `[virtualenv]`

This section is optional.

- `python_version` — Python version for the virtual environment. If omitted, `odoo-compose` chooses a default version based on the selected Odoo version.
- `managed_python` — whether `uv` should install and manage Python automatically. Default: `true`.
- `requirements` — additional Python requirements to install. Multi-line list.
- `constraints` — dependency constraints used during resolution without installing packages by themselves. Explicit `requirements` take priority over matching constraints. Multi-line list.
- `build_constraints` — additional build constraints used during dependency compilation. Multi-line list.
- `requirements_ignore` — package names to ignore when collecting requirements from addon repositories. Multi-line list.

Example:

```ini
[virtualenv]
managed_python = false
python_version = 3.11
requirements =
  lxml>=6
  psycopg2-binary==2.9.9
constraints =
  urllib3<2
requirements_ignore =
  psycopg2
```

### `[odoo]`

This section is required.

- `version` — Odoo version in `X.0` format, for example `18.0`. Required.
- `path` — local Odoo source directory. Relative paths are resolved relative to `ROOT/`.
- `repo` — Git repository URL for Odoo. Default: the official Odoo repository.
- `branch` — Git branch to check out. Default: the same value as `version`.
- `commit` — optional Git commit to check out after fetching the selected branch. When set, the repository is pinned to that exact revision.
- `shallow` — whether to use a shallow clone. Default: `true`. Ignored when `commit` is set.

Odoo must use exactly one of these source modes:

- local Odoo source: `version` + `path`
- Git-managed Odoo source: `version` + optional `repo`, `branch`, `commit`, and `shallow`

Git-managed example:

```ini
[odoo]
version = 18.0
repo = https://github.com/odoo/odoo.git
branch = 18.0
commit = e6ec487
shallow = true
```

Local source example:

```ini
[odoo]
version = 18.0
path = ../odoo
```

### `[addons.<name>]`

Addon sections are optional. You can define as many as needed.

- `path` — local directory containing Odoo addons. Relative paths are resolved relative to `ROOT/`.
- `repo` — Git repository URL. Required for Git-managed addons.
- `branch` — Git branch to check out. Required for Git-managed addons.
- `commit` — optional Git commit. When set, the repository is pinned to that exact revision.
- `shallow` — whether to use a shallow clone. Default: `true`. Ignored when `commit` is set.
- `subdirectory` — optional directory containing Odoo addons, relative to the Git repository root. Default: `.` (repository root). Use `/` separators on every platform. The directory must exist when used. Absolute paths, parent traversal and paths resolving outside the repository are not allowed.

Each addon must use exactly one of these source types:

- local addon path: `path`
- Git repository: `repo` + `branch` (+ optional `commit`, `shallow` and `subdirectory`)

Git repositories are cloned into `ROOT/odoo-addons/<name>/`, and the selected addon directory is added to the generated `addons_path`.

For each addon source, only the `requirements.txt` located directly in the selected addon directory is collected, if present. Its path is logged at INFO level.

For example, `repo` with `subdirectory = third-party/oca-web` in
`[addons.oca-web]` selects `ROOT/odoo-addons/oca-web/third-party/oca-web`
from the checkout. The same Git repository can be configured multiple times
using distinct addon source names, branches, and subdirectories. For `path`,
point directly to the desired addon directory; `subdirectory` is not supported.

See [Addon sources](#addon-sources) for examples of local directories, external
Git repositories, and addon directories within a project Git repository.

### `[docker]`

This section is optional.

- `restart` — restart policy for Odoo, PostgreSQL and optional Mailpit (`no`, `always`, `unless-stopped`, or `on-failure`). Default: `unless-stopped`.
- `base_image` — Docker image used as the base image in generated Dockerfiles. Default: `odoo:${odoo:version}`.
- `odoo_source` — selects the Odoo source for Docker. `image` uses Odoo from `base_image`; `workspace` uses the workspace Odoo source. Default: `image`.
- `postgres_version` — PostgreSQL major version used by the local Docker Compose database service. Default: `16`.
- `restic_version` — version of `restic/restic` in generated local and deploy Dockerfiles. Default: `0.19.1`. An explicitly set value must be a concrete version; empty values and `latest` are invalid.
- `mailpit_enabled` — enables a persistent Mailpit service in the local Docker workflow for SMTP and POP3 mail testing. Default: `false`. It does not affect the deploy build context.
- `mailpit_version` — version of `ghcr.io/axllent/mailpit` in local Compose. Default: `v1.31.3`. An explicitly set value must be a concrete version; empty values and `latest` are invalid.
- `mailpit_webui_port` — host port used for the Mailpit web UI. Default: `8025`. The internal Mailpit web UI port remains `8025`.
- `odoo_cpus`, `db_cpus`, `mailpit_cpus` — optional CPU limits for the respective Compose services; positive decimal CPU counts such as `0.5` or `2.0`.
- `odoo_mem_limit`, `db_mem_limit`, `mailpit_mem_limit` — optional memory limits for the respective Compose services; positive amounts such as `256m` or `4g`.

Example:

```ini
[docker]
restart = no
postgres_version = 18
restic_version = 0.19.1
mailpit_enabled = true
mailpit_version = v1.31.3
mailpit_webui_port = 18025
```

### `[docker.share.<name>]`

Each section defines one read-write host-directory bind mount for the generated Odoo Compose service.

- `source` — required host directory. Relative paths are resolved relative to `ROOT/`; absolute paths are preserved.
- `target` — required absolute path inside the Odoo container.

The generated mount always sets `bind.create_host_path: false`. The source directory must therefore be created or mounted, and its permissions prepared, by host provisioning or the deployment process before Docker starts. `odoo-compose` does not create, `chmod`, or `chown` share sources.

Example:

```ini
[docker.share.exchange]
source = /mnt/nfs/exchange
target = /mnt/exchange
```

The same share can be configured through the CLI:

```bash
odoo-compose docker setup \
  --set docker.share.exchange:source=/mnt/nfs/exchange \
  --set docker.share.exchange:target=/mnt/exchange
```

### `[neutralize]`

This section is optional.

- `paths` — ordered, multi-line list of custom SQL script directories. Relative paths are resolved from workspace ROOT; absolute paths are supported. If omitted, defaults to `ROOT/neutralize/` (optional).

Example:

```ini
[neutralize]
paths =
    ${project}/neutralize/common
    ${project}/neutralize/testing
```

See the [neutralize command](#neutralize) for execution and preview behavior.

### `[config]`

This section is optional.

When present, it contains Odoo server configuration values written into `ROOT/odoo-configs/odoo-server.conf`.

For `odoo-compose venv`, omitting `[config]` still generates a valid config file with generated values such as `addons_path` and `data_dir`. The Docker workflow does not generate `odoo-server.conf`.

You can define standard Odoo configuration options here.

Special rules:

- `addons_path` must not be set in `[config]`. `odoo-compose` always generates it automatically.
- `data_dir` may be set in `[config]`. If provided, it overrides the default data directory location.

Example:

```ini
[config]
db_host = 127.0.0.1
db_port = 5432
db_name = odoo
db_user = odoo
db_password = odoo
http_port = 8069
```

---

## Running tests

From the repository root:

With [uv](https://docs.astral.sh/uv/) installed, run:

```bash
uv run pytest                         # All available tests
uv run pytest -m "not integration"    # Fast tests only
uv run pytest -m integration          # Integration tests only
uv run pytest tests/test_git.py       # Specific test file
```

Integration tests use Docker to prepare Odoo and PostgreSQL automatically.
Unavailable platform-specific tests are reported as `SKIP`.
GitHub Actions uses the same pytest commands. See [tests/README.md](tests/README.md).
