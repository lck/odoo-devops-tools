# odoo-compose

**Build reproducible Odoo workspaces.**

`odoo-compose`, provided by the `odoo-devops-tools` package, helps you build and maintain Odoo environments from `odoo-project.ini`, whether you prefer Docker or a native Python virtual environment.

## Key features

- **Reproducible workspaces** — set up the same Odoo environment from a shared project configuration.
- **Docker and native workflows** — run Odoo with Docker Compose and optional Mailpit, or directly on your machine in a Python virtual environment.
- **Source and dependency management** — keep Odoo, addons, Python versions and dependencies under control.
- **Composable configuration** — share project settings while keeping local changes separate, using INI layers, variables and CLI overrides.
- **Portable workflows** — prepare verified bundles to recreate your workspace on another compatible machine, even offline.
- **Deployment** — prepare self-contained Docker build contexts for testing and production.
- **Database and filestore management** — back up and restore your data, use Restic for backups, and neutralize databases for development or testing.
- **Standalone and dependency-free** — use a single Python script without installing any third-party Python libraries.

---

## System requirements

- **git**: [https://git-scm.com/install/](https://git-scm.com/install/)
- **uv**: [https://docs.astral.sh/uv/getting-started/installation/](https://docs.astral.sh/uv/getting-started/installation/)
- **Docker**: [https://docs.docker.com/get-docker/](https://docs.docker.com/get-docker/) — optional, for Docker workflows.
- **PostgreSQL** — required for native development; provided automatically by the Docker workflow.
- **Python 3.9+** — required when running the standalone script directly.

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

## Quickstart

Create a standard Odoo Community environment with either Docker or a native Python virtual environment.

**Docker** (with Docker running):

```bash
odoo-compose docker init my-project
cd my-project
odoo-compose docker setup --sync --build
odoo-compose docker up
```

**Venv** (with PostgreSQL running and a database user configured):

```bash
odoo-compose venv init my-project
cd my-project
# Check the PostgreSQL settings in odoo-project.ini before setup.
odoo-compose venv setup --sync --build
odoo-compose venv start
```

In both workflows, `init` creates the project, `setup --sync --build` prepares the workspace, and `docker up` or `venv start` starts Odoo.

Open [http://localhost:8069](http://localhost:8069) and create your first Odoo database.

To stop the environment, use `odoo-compose docker stop` or `odoo-compose venv stop`. Docker `down` also removes the containers and networks.

For more details, see [Docker workflow](#1-docker-workflow) and [Native development with venv](#2-native-development-with-venv).

## Shell autocompletion

Shell autocompletion makes working with `odoo-compose` faster and easier. Instead of remembering every command or option, simply press TAB to discover available commands, options and file paths.

No additional Python libraries are required. Enable autocompletion for your preferred shell:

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

Restart your shell or reload its configuration. Try [`odoo-compose docker setup --sy<TAB>`](#setup).

## Usage

`odoo-compose` supports two workflows for running Odoo:

- **Docker (`odoo-compose docker`)** — run Odoo and PostgreSQL together with Docker Compose.
- **Native (`odoo-compose venv`)** — run Odoo directly on your machine in a Python virtual environment.

Both workflows use the same configuration format.

### Recommended project layout

The recommended project layout helps you organize your custom and third-party addons, share your project with other developers, and maintain independent local development environments.

[`init`](#init) creates the project layout; [`setup`](#setup) provisions the workspace. This layout is recommended, not required.

```text
my-project/
├── addons/                    # Custom addons (tracked)
├── third-party/               # Vendored external addons (tracked)
├── neutralize/                # Neutralization scripts (tracked)
├── odoo-project.ini           # Shared configuration (tracked)
├── odoo-project.override.ini  # Optional local overrides (ignored)
├── workspace/                 # Entirely generated, ignored
│   ├── bin/                   # Optional native helper tools
│   ├── docker/                # Docker artifacts
│   ├── odoo/                  # Odoo source
│   ├── odoo-addons/           # Addon sources
│   ├── odoo-configs/          # Odoo configuration
│   ├── odoo-data/             # Odoo data
│   ├── odoo-logs/             # Runtime logs
│   ├── odoo-backups/          # Backups
│   ├── wheelhouse/            # Python wheels
│   ├── venv/                  # Python virtual environment
│   ├── compose.yaml           # Docker Compose file
│   └── odoo-project.ini       # Effective configuration
├── .gitignore
└── README.md
```

[`setup`](#setup) combines the shared `odoo-project.ini` with the optional [`odoo-project.override.ini`](#configuration-override-odoo-projectoverrideini). The result is saved in `workspace/odoo-project.ini` and used by runtime commands. Use [`setup workspace`](#setup) if you want to keep those settings without reapplying the original files.

### Addon sources

Whether you use Docker or Venv, you can work with addons already on your machine or let `odoo-compose` fetch them from Git. Choose one of these three approaches for each addon section in `odoo-project.ini`. The comments in the examples show the resulting `addons_path` entries for a Venv project in `/projects/my-project/`.

#### Local addons (`path`)

For day-to-day development, keep your own addons in `addons/` and copies of external addons in `third-party/` within your project repository.

```ini
[addons.custom]
path = ${project}/addons
# addons_path: /projects/my-project/addons

[addons.oca-web]
path = ${project}/third-party/oca-web
# addons_path: /projects/my-project/third-party/oca-web
```

[`init`](#init) already configures the custom addon directory. You work directly with the local files, and your project repository keeps track of their versions and changes.

#### External Git repositories (`repo`)

If addons are maintained in separate Git repositories, such as OCA, let `odoo-compose` fetch them using `repo` and `branch`:

```ini
[addons.oca-web]
repo = https://github.com/OCA/web.git
branch = ${odoo:version}
# addons_path: /projects/my-project/workspace/odoo-addons/oca-web
```

[`setup --sync`](#setup) downloads or updates these repositories in `workspace/odoo-addons/`. Use `commit` if you need to keep an addon at a specific revision.

#### Addons from a project Git repository (`repo` + `subdirectory`)

When you want to use addons from an existing project repository in a separate workspace, for example in CI/CD or deployment, use `subdirectory` to select the addon folder:

```ini
[addons.custom]
repo = https://github.com/my-company/my-project.git
branch = main
subdirectory = addons
# addons_path: /projects/my-project/workspace/odoo-addons/custom/addons

[addons.oca-web]
repo = https://github.com/my-company/my-project.git
branch = main
subdirectory = third-party/oca-web
# addons_path: /projects/my-project/workspace/odoo-addons/oca-web/third-party/oca-web
```

Each addon section gets its own Git checkout, so you work with the selected Git revision rather than the local files you may be editing with `path`.

#### Automatic addon path configuration

You can combine local addons and Git repositories in the same project. `odoo-compose` automatically generates `addons_path` from your project configuration, including the standard Odoo addons and all configured addon sources. This works with both Docker and Venv, so there is no need to manage addon paths manually.

#### Python dependencies

If your addons need additional Python packages, place a `requirements.txt` file directly in the configured addon directory:

```text
addons/
├── requirements.txt
├── my_module/
│   └── __manifest__.py
└── another_module/
    └── __manifest__.py
```

`odoo-compose` automatically collects these requirements together with those from the other configured addon sources. The packages are installed when preparing the virtual environment or building the Docker image.

Only the `requirements.txt` directly inside each configured addon directory is used; subdirectories are not searched.

For all available addon source settings, see the [addon source reference](#addonsname).

## 1. Docker workflow

With Docker running, create the project, prepare the workspace and start Odoo:

```bash
odoo-compose docker init my-project
cd my-project
odoo-compose docker setup --sync --build
odoo-compose docker up
```

Docker Compose runs both Odoo and PostgreSQL for you. Open [http://localhost:8069](http://localhost:8069) to access Odoo, or use [`down`](#down) to stop the environment.

If you prefer, create the initial database from the command line instead of the web interface:

```bash
odoo-compose docker run -i base --without-demo=all --stop-after-init
```

Local overrides in [`odoo-project.override.ini`](#configuration-override-odoo-projectoverrideini) are applied automatically by setup.

By default, Docker services restart automatically with `restart: unless-stopped`. If you do not want your development environment to start again after restarting your machine or Docker, set `restart = no` in `[docker]`, or change the effective configuration directly:

```bash
odoo-compose docker setup workspace --build --set docker:restart=no
odoo-compose docker up
```

### 1.1. Adding extra addons

Add the new addon sources to `odoo-project.ini` (see [Addon sources](#addon-sources)). Apply the changes and rebuild the image so the new Python dependencies are available:

```bash
odoo-compose docker setup --sync --build
odoo-compose docker up
```

Your addon files are mounted directly into the container. `--sync` updates only Git-managed sources. Install the new modules and update them as you continue working:

```bash
odoo-compose docker run -i web_notify --without-demo=all --stop-after-init
odoo-compose docker update
```

### 1.2. Running Odoo from workspace source

Normally, Docker runs the Odoo version provided by `[docker].base_image`. If you work on a custom Odoo version or want to use your own Odoo repository, configure it like this:

```ini
[odoo]
version = 19.0
repo = git@github.com:my-company/odoo.git
branch = 19.0-custom-odoo

[docker]
odoo_source = workspace
```

```bash
odoo-compose docker setup --sync --build
odoo-compose docker up
```

The workspace Odoo source is mounted read-only at `/opt/odoo`. The generated image removes the original Odoo Python source from the base image but keeps its installed dependencies.

### 1.3. Mail testing with Mailpit

Use [Mailpit](https://mailpit.axllent.org/) to see the emails Odoo sends during development without delivering them to real recipients:

```ini
[docker]
mailpit_enabled = true
```

```bash
odoo-compose docker setup
odoo-compose docker up
```

Open [http://localhost:8025](http://localhost:8025) to view captured emails. If you run multiple workspaces, give each Mailpit web interface its own port using `mailpit_webui_port`. The local Odoo configuration overrides `smtp_server`, `smtp_port`, `smtp_ssl`, `smtp_user` and `smtp_password` to send mail to `mailpit:1025`. Your deployment keeps the original `[config]` settings.

You can also test incoming mail: configure POP3 with server `mailpit`, port `1110`, username/password `odoo` / `odoo`, and SSL/TLS disabled.

Mailpit is only part of the local Docker environment; it is not included in the deploy build context.

### 1.4. Creating a Docker deploy build context

When you want to build a Docker image for CI/CD, testing, staging or production, generate a self-contained build context:

```bash
odoo-compose docker setup --sync --create-docker-deploy
```

This creates:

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

Build the deployment image from the generated context:

```bash
docker build -t my-odoo:latest workspace/docker/deploy/
```

The resulting image includes your addons at `/mnt/extra-addons/` and, with `odoo_source = workspace`, your synchronized Odoo source at `/opt/odoo`. You can use the image without mounting the original workspace sources. Use [`setup workspace`](#setup) to build from the current effective settings instead of reapplying the original configuration files.

---

## 2. Native development with venv

Create the project:

```bash
odoo-compose venv init my-project
cd my-project
```

Check the PostgreSQL settings in the generated `odoo-project.ini` before setting up the workspace. Make sure PostgreSQL is running and your database user exists. Keep real credentials in your ignored [`odoo-project.override.ini`](#configuration-override-odoo-projectoverrideini).

```bash
odoo-compose venv setup --sync --build
odoo-compose venv start
```

Odoo runs in the background using `workspace/odoo-configs/odoo-server.conf`. Open [http://localhost:8069](http://localhost:8069) to access it, or use [`stop`](#stop) to stop it. To run Odoo in the foreground instead, use [`run`](#run) and press Ctrl+C to stop it.

Local overrides in [`odoo-project.override.ini`](#configuration-override-odoo-projectoverrideini) are applied automatically by setup.

### 2.1. Adding extra addons

Add the new addon sources to `odoo-project.ini` (see [Addon sources](#addon-sources)). Apply the changes and recreate the virtual environment so the new Python dependencies are installed:

```bash
odoo-compose venv setup --sync --build
```

Install the new modules and update them as you continue working:

```bash
odoo-compose venv run -i web_notify --without-demo=all --stop-after-init
odoo-compose venv update
```

[`update`](#update) uses `click-odoo-update` with your workspace configuration.

### 2.2. Using system Python instead of managed Python

By default, `uv` takes care of the requested Python version for you. If you prefer to use Python already installed on your machine, set `managed_python = false` and choose a suitable `python_version` (3.11 is just an example):

```ini
[virtualenv]
managed_python = false
python_version = 3.11
```

Stop Odoo and recreate the virtual environment:

```bash
odoo-compose venv setup --sync --build
```

---

## 3. Managing Python requirements

If your project needs additional Python packages or different versions from those specified by Odoo or its addons, customize the `[virtualenv]` section in `odoo-project.ini` or [`odoo-project.override.ini`](#configuration-override-odoo-projectoverrideini). These settings work with both Docker and Venv:

- `requirements` — add packages or choose specific versions, taking precedence over collected requirements and matching constraints.
- `constraints` — limit which versions may be installed without adding packages on their own.
- `build_constraints` — limit dependency versions used when building packages.
- `requirements_ignore` — skip packages listed in collected repository requirements.

### 3.1. Add or pin packages

```ini
[virtualenv]
requirements =
    requests==2.32.3
    boto3==1.35.99
```

### 3.2. Constrain dependency versions

```ini
[virtualenv]
constraints =
    urllib3<2
    lxml<6
```

### 3.3. Override a package with a different one

For example, replace `psycopg2` with `psycopg2-binary`:

```ini
[virtualenv]
requirements =
    psycopg2-binary==2.9.9
requirements_ignore =
    psycopg2
```

After changing dependencies, apply your configuration again (including any local overrides) and rebuild the environment:

```bash
# Docker
odoo-compose docker setup --sync --build
odoo-compose docker up

# Native (stop Odoo first)
odoo-compose venv setup --sync --build
```

---

## 4. Creating portable workspace bundles

Use a portable bundle to recreate your Odoo workspace on another machine without downloading sources or Python packages again. The ZIP contains:

```text
odoo/
odoo-addons/
wheelhouse/
manifest.json
odoo-project.ini
```

The bundle does not include the virtualenv, data, backups, logs, generated files, Git history or neutralization scripts. The `[neutralize]` section is also excluded. If your project uses custom neutralization scripts or other external files, copy them separately and configure their paths on the target machine.

### 4.1. Create a workspace bundle

On a machine with internet access, prepare the workspace and create a bundle. Include local overrides if needed:

```bash
odoo-compose venv setup --sync --build-bundle
```

The bundle is created only after a successful virtualenv build. Add `--reuse-wheelhouse` to rebuild the virtualenv from existing wheels without rebuilding the wheelhouse.

By default, the bundle is saved to `workspace/bundles/workspace-bundle.zip`. To choose another destination:

```bash
odoo-compose venv setup --sync --build-bundle workspace/bundles/production-bundle.zip
```

#### 4.1.1. Including uncommitted changes

To include uncommitted changes, use `--allow-dirty-bundle` with your existing sources and omit `--sync`:

```bash
odoo-compose venv setup --build-bundle --allow-dirty-bundle
```

### 4.2. Recreate a workspace from a bundle

Copy the ZIP to the target machine and import it into an empty workspace. The original project repository is not needed.

Sensitive values in the bundled configuration, such as database passwords, are cleared. The `[system_parameters]` section is omitted. Provide any required settings on the target machine:

```bash
odoo-compose venv setup --restore-bundle production-bundle.zip \
  -r workspace \
  --set config:db_host=127.0.0.1 \
  --set config:db_name=odoo \
  --set config:db_user=odoo \
  --set config:db_password=odoo
```

Import verifies the bundle format, platform, architecture, file integrity and archive safety, then extracts the files, recreates the virtualenv from the bundled wheels and generates the configuration. The imported manifest is saved to `ROOT/.odt-env/imported-bundle-manifest.json`.

Without `--root`, the current directory is used and must be empty.

> **Compatibility:** Use compatible platforms and CPU architectures. The target needs `uv` and the required Python version. For offline use, install or cache Python beforehand, or use `managed_python = false` with a suitable system Python.

---

## 5. Working with production backups

Use a copy of your production database and filestore to reproduce real issues or test changes locally without affecting production.

Before restoring, check that the selected database and filestore belong to your development workspace. Stop Odoo and keep the development environment isolated from production services (including outgoing mail and external integrations), even during module updates and neutralization. Keep PostgreSQL available. Run each step in order and stop if any command fails.

The examples below run from the project root and use backups stored in `workspace/odoo-backups/`. Add `--force` only if you intend to replace an existing target database or filestore.

**Docker workflow**

Stop only the Odoo service so PostgreSQL remains available:

```bash
odoo-compose docker stop odoo
odoo-compose docker restore-db --copy workspace/odoo-backups/production.dump
odoo-compose docker restore-filestore workspace/odoo-backups/production-filestore.tar.gz
odoo-compose docker update --all
odoo-compose docker neutralize
```

**Native workflow**

If Odoo is running in the foreground, stop it with `Ctrl+C` first:

```bash
odoo-compose venv stop
odoo-compose venv restore-db --copy workspace/odoo-backups/production.dump
odoo-compose venv restore-filestore workspace/odoo-backups/production-filestore.tar.gz
odoo-compose venv update --all
odoo-compose venv neutralize
```

If the restored database already matches your addon code, you can skip [`update --all`](#update). The example updates first so that [`neutralize`](#neutralize) can run against the updated database. Do not rely on neutralization alone to protect production services.

Once neutralization has succeeded and you have checked that the development settings are safe, restart Odoo with `odoo-compose docker up odoo` or [`odoo-compose venv start`](#start).

---

## Standalone and embedded usage

You can also use `odoo-compose` without installing the package. Copy `odoo_devops_tools/odoo_compose.py` alongside `odoo-project.ini` and run it directly. The script uses only the Python standard library, and you do not need to follow the recommended project layout.

```bash
# Docker
python odoo_compose.py docker setup odoo-project.ini --sync --build
python odoo_compose.py docker up

# Native
python odoo_compose.py venv setup odoo-project.ini --sync --build
python odoo_compose.py venv start
```

---

## Command reference

Use `odoo-compose <docker|venv> <command> --help` for command-specific help. Running `odoo-compose` without arguments displays global help.

### Choosing a workspace directory

`odoo-compose` determines which workspace to use in the following order:

1. **Using the `--root` option**

   ```bash
   odoo-compose venv run -r workspace
   ```

2. **Using the workspace `root` option in `odoo-project.ini`**

   ```ini
   [workspace]
   root = workspace
   ```

3. **Using the directory containing the specified configuration file**

   ```bash
   odoo-compose venv run workspace/odoo-project.ini
   ```

4. **Running directly from inside the workspace**

   ```bash
   cd workspace 
   odoo-compose venv run
   ```

### Overview

<dl class="cli-reference">
<dt><a href="#init"><code>init</code></a></dt>
<dd><p>Create a project repository template without provisioning.</p></dd>
<dt><a href="#setup"><code>setup</code></a></dt>
<dd><p>Create or update a workspace, optionally synchronizing sources and generating artifacts.</p></dd>
<dt><a href="#up"><code>up</code></a></dt>
<dd><p>Create, update, and start Docker containers in the background.</p></dd>
<dt><a href="#down"><code>down</code></a></dt>
<dd><p>Stop and remove Docker containers and, for the whole project, its networks while preserving data.</p></dd>
<dt><a href="#start"><code>start</code></a></dt>
<dd><p>Start existing Docker containers or native Odoo in the background.</p></dd>
<dt><a href="#stop"><code>stop</code></a></dt>
<dd><p>Stop running services while preserving the runtime environment and data.</p></dd>
<dt><a href="#status"><code>status</code></a></dt>
<dd><p>Show the current runtime state.</p></dd>
<dt><a href="#inspect"><code>inspect</code></a></dt>
<dd><p>Inspect the effective workspace environment.</p></dd>
<dt><a href="#run"><code>run</code></a></dt>
<dd><p>Run Odoo in the foreground with optional additional arguments.</p></dd>
<dt><a href="#shell"><code>shell</code></a></dt>
<dd><p>Open an Odoo shell.</p></dd>
<dt><a href="#psql"><code>psql</code></a></dt>
<dd><p>Open a PostgreSQL shell or execute SQL.</p></dd>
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
<dt><a href="#set-system-parameters"><code>set-system-parameters</code></a></dt>
<dd><p>Apply configured Odoo system parameters to the database.</p></dd>
<dt><a href="#completion"><code>completion</code></a></dt>
<dd><p>Generate terminal completion definitions.</p></dd>
</dl>

### `init`

Create the [recommended project layout](#recommended-project-layout) for either workflow. This prepares the project files and directories without initializing Git, fetching sources, provisioning a workspace or starting services. You can use an existing directory, but the command stops before writing anything if a file it would generate already exists. Customize `odoo-project.ini` with `--set` and `--extra-var`, and keep credentials in the ignored [`odoo-project.override.ini`](#configuration-override-odoo-projectoverrideini).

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
<dd><p>Override or inject a <code>[vars]</code> value in the generated <code>odoo-project.ini</code>; repeatable.</p></dd>
<dt><code>-S</code>, <code>--set</code> <i>SECTION:KEY=VALUE</i></dt>
<dd><p>Override or create supported settings in the generated <code>odoo-project.ini</code>; repeatable. Uses the same options as <a href="#setup"><code>setup</code></a>.</p></dd>
</dl>

**Examples**

```bash
# From the parent directory, choose either workflow:
odoo-compose docker init my-project -S odoo:version=19.0
odoo-compose venv init my-project -S odoo:version=19.0
```

### `setup`

Create or update an Odoo workspace and save its effective settings in `ROOT/odoo-project.ini`. See [choosing a workspace directory](#choosing-a-workspace-directory) and [recommended project layout](#recommended-project-layout). [`setup`](#setup) requires a configuration and does not create one from defaults; use [`init`](#init) to create a project configuration.

**Usage**

```text
odoo-compose docker setup [ROOT|INI] [OPTIONS]
odoo-compose venv setup [ROOT|INI] [OPTIONS]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory, local project INI file, Git-based INI source, or URL. A directory uses its existing <code>odoo-project.ini</code>. An omitted argument loads <code>odoo-project.ini</code> (see <a href="#choosing-a-workspace-directory">choosing a workspace directory</a>). A local source outside the effective configuration path is preserved.
<br/><br/>Git source syntax: <code>git+REPO_URL//PATH/TO/PROJECT.ini?ref=REF</code>.
</p></dd>
</dl>

**Options**

**Paths and configuration**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Workspace root (created if needed when provisioning from an explicit INI or bundle). Defaults to the positional workspace, <code>[workspace] root</code> in the primary local INI, its directory or the current directory.</p></dd>
<dt><code>-i</code>, <code>--include</code> <i>INI</i></dt>
<dd><p>Include another INI layer; repeatable, with later layers taking precedence. The primary INI is the first layer; include layers cannot change ROOT. If neither a positional ROOT|INI nor <code>--include</code> is given, setup automatically includes <a href="#configuration-override-odoo-projectoverrideini"><code>odoo-project.override.ini</code></a> next to the default INI, if present.</p></dd>
<dt><code>-e</code>, <code>--extra-var</code> <i>KEY=VALUE</i></dt>
<dd><p>Override or inject a <code>[vars]</code> value; repeatable.</p></dd>
<dt><code>-S</code>, <code>--set</code> <i>SECTION:KEY=VALUE</i></dt>
<dd><p>Override or create supported project settings; repeatable. Structured sections accept documented keys; <code>[config]</code> accepts standard Odoo options except <code>addons_path</code>, and <code>[system_parameters]</code> accepts arbitrary parameter names.</p></dd>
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
<dt><code>--sync [odoo|addons|all]</code></dt>
<dd><p>Synchronize selected Git sources. Without a target, sync the sources needed by the workflow: Git addons and Odoo for Venv or Docker with <code>odoo_source = workspace</code>. Use <code>all</code> to explicitly select both.</p></dd>
<dt><code>--sync-force [odoo|addons|all]</code></dt>
<dd><p>Reclone selected Git repositories, discarding local changes. Local sources configured with <code>path</code> are never removed. Combine with <code>--sync</code> to synchronize other sources normally, e.g. <code>--sync --sync-force addons</code>.</p></dd>
</dl>

> **Note:** Normal synchronization protects uncommitted changes and unpublished commits. Use <code>--sync-force</code> only when you intend to discard local changes.

**Runtime build**

<dl class="cli-reference">
<dt><code>--build</code></dt>
<dd><p>Build all locally buildable Docker images, or recreate <code>ROOT/venv</code> and rebuild the wheelhouse for Venv. Does not start services.</p></dd>
<dt><code>--pull [SERVICE ...]</code></dt>
<dd><p>Refresh images for selected Docker services, or all non-buildable services if no names are given. Combine with <code>--build</code> to refresh the selected buildable services' base images (all base images if no names are given). Explicitly selecting a buildable service requires <code>--build</code>. The build still covers all buildable services.</p></dd>
</dl>

```bash
# Refresh only Odoo base images and build
odoo-compose docker setup --sync --build --pull odoo
# Refresh only PostgreSQL (without building)
odoo-compose docker setup --pull db
# Refresh all images and build
odoo-compose docker setup --pull --build
```

Place an explicit `ROOT|INI` argument before `--pull`, or use `--root`.

**Virtualenv, tools and bundles (Venv only)**

<dl class="cli-reference">
<dt><code>--install-tools</code> <i>[TOOL[=VERSION] ...]</i></dt>
<dd><p>Install Mailpit and Restic into <code>ROOT/bin/</code>. Without tool names, install both in their default versions. Select individual tools, specify a version or use <code>latest</code> for the latest stable release. Existing matching versions are skipped. Downloads are verified with SHA-256 before replacing binaries.</p></dd>
<dt><code>--reuse-wheelhouse</code></dt>
<dd><p>Use the existing wheelhouse and dependency lock instead of rebuilding them. Requires <code>--build</code> or <code>--build-bundle</code>.</p></dd>
<dt><code>--clear-pip-cache</code></dt>
<dd><p>Clear pip cache before rebuilding the wheelhouse. Cannot be combined with <code>--reuse-wheelhouse</code>.</p></dd>
<dt><code>--build-bundle</code> <i>[BUNDLE]</i></dt>
<dd><p>Run a build, then create a verified portable ZIP containing sources, a sanitized <code>odoo-project.ini</code> and the wheelhouse. Default output: <code>ROOT/bundles/ROOT-NAME-bundle.zip</code>. Explicit relative paths are resolved from the current directory.</p></dd>
<dt><code>--allow-dirty-bundle</code></dt>
<dd><p>Allow bundle creation from repositories with uncommitted changes; otherwise dirty repositories abort the operation.</p></dd>
<dt><code>--restore-bundle</code> <i>BUNDLE</i></dt>
<dd><p>Verify and import a bundle into an empty <code>ROOT</code> and recreate the virtualenv from its wheelhouse. Does not generate Docker artifacts and cannot be combined with <code>--create-docker-deploy</code>.</p></dd>
</dl>

Examples for native helper tools:

```bash
odoo-compose venv setup --install-tools
odoo-compose venv setup --install-tools restic
odoo-compose venv setup --install-tools mailpit=latest restic=0.19.1
```

Tools are downloaded from their official GitHub releases for Linux, macOS or Windows where matching verified binaries are available. Defaults match the built-in Docker versions. Mailpit is not started automatically; run it from `ROOT/bin/`. The tools are not included in workspace bundles.

**Deployment (Docker only)**

<dl class="cli-reference">
<dt><code>--create-docker-deploy</code></dt>
<dd><p>Generate a self-contained deployment build context under <code>ROOT/docker/deploy/</code>.</p></dd>
</dl>

**Examples**

```bash
# Reapply shared and automatic override configuration:
odoo-compose docker setup --sync --build
odoo-compose venv setup --sync --build

# Explicitly select a layer (no automatic override):
odoo-compose docker setup -i odoo-project.prod.ini --sync --build

# Reuse effective configuration:
odoo-compose venv setup workspace --sync

# Choose a different workspace:
odoo-compose venv setup odoo-project.ini -r testing --sync --build

# Provision from a remote INI:
odoo-compose docker setup 'https://github.com/lck/odoo-devops-tools/blob/main/examples/odoo-project.ini' -r workspace
```

### `up`

Docker only. Regenerate the local Docker build context, Odoo config and `compose.yaml`, then run `docker compose up -d --wait`. Create or recreate containers when required and start services in the background, including dependencies as Compose normally does. Does not synchronize Git sources. Use `up` (not `start`) to apply a newly pulled or built image.

**Usage**

```text
odoo-compose docker up [-r ROOT] [--build] [--recreate] [--wait-timeout SECONDS] [SERVICE ...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>SERVICE</code></dt>
<dd><p>Optional service names separated by spaces. Omit to select all services. Docker uses Compose service names; Venv currently supports only <code>odoo</code>.</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Select an existing workspace (overrides <code>[workspace] root</code> in the primary local INI).</p></dd>
<dt><code>--build</code></dt>
<dd><p>Build Docker images before starting the services. Useful during development.</p></dd>
<dt><code>--recreate</code></dt>
<dd><p>Force recreation of the Odoo container only; requires Odoo to be selected.</p></dd>
<dt><code>--wait-timeout</code> <i>SECONDS</i></dt>
<dd><p>Maximum time to wait for service readiness, in positive seconds. Passed to Compose; omitted by default.</p></dd>
</dl>

### `down`

Docker only. Stop and remove selected containers via `docker compose down` (without `--volumes`). With no services, also remove project networks as Compose normally does.

**Usage**

```text
odoo-compose docker down [-r ROOT] [SERVICE ...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>SERVICE</code></dt>
<dd><p>Optional service names separated by spaces. Omit to select all services. Docker uses Compose service names; Venv currently supports only <code>odoo</code>.</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Select an existing workspace (overrides <code>[workspace] root</code> in the primary local INI).</p></dd>
</dl>

### `start`

Docker starts existing containers in the background without creating or updating them (`docker compose start`). Venv regenerates its configuration and starts the tracked Odoo process in the background, using the existing virtualenv. It does not fetch sources or rebuild the virtualenv.

**Usage**

```text
odoo-compose docker start [-r ROOT] [SERVICE ...]
odoo-compose venv start [-r ROOT] [--wait-timeout SECONDS] [SERVICE ...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>SERVICE</code></dt>
<dd><p>Optional service names separated by spaces. Omit to select all services. Docker uses Compose service names; Venv currently supports only <code>odoo</code>.</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Select an existing workspace (overrides <code>[workspace] root</code> in the primary local INI).</p></dd>
<dt><code>--wait-timeout</code> <i>SECONDS</i></dt>
<dd><p>Maximum time to wait for service readiness, in positive seconds. Venv only. Wait for a live Odoo process to respond to HTTP; without this option, only the existing startup check is performed. A timeout returns a failure but leaves the process tracked so it can be inspected or stopped. HTTP readiness does not guarantee database or module health.</p></dd>
</dl>

### `stop`

Docker stops containers without removing them (`docker compose stop`). Venv gracefully stops only the verified managed Odoo process. Data is preserved.

**Usage**

```text
odoo-compose docker stop [-r ROOT] [SERVICE ...]
odoo-compose venv stop [-r ROOT] [SERVICE ...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>SERVICE</code></dt>
<dd><p>Optional service names separated by spaces. Omit to select all services. Docker uses Compose service names; Venv currently supports only <code>odoo</code>.</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Select an existing workspace (overrides <code>[workspace] root</code> in the primary local INI).</p></dd>
</dl>

### `status`

Display the Docker Compose service table (`docker compose ps -a`) or the native tracked Odoo process status, without changing the workspace.

**Usage**

```text
odoo-compose docker status [-r ROOT] [SERVICE ...]
odoo-compose venv status [-r ROOT] [SERVICE ...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>SERVICE</code></dt>
<dd><p>Optional service names separated by spaces. Omit to select all services. Docker uses Compose service names; Venv currently supports only <code>odoo</code>.</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Select an existing workspace (overrides <code>[workspace] root</code> in the primary local INI).</p></dd>
</dl>

### `inspect`

Inspect the effective workspace environment used by runtime commands, including configuration, paths, Odoo and addon sources, Git revisions and database settings. Read-only; no running services or recommended project layout required. Uses the same workspace selection as `status` and does not reload configuration overrides. Reports local settings and generated files, not live containers or Compose environment overrides.

**Usage**

```text
odoo-compose docker inspect [-r ROOT]
odoo-compose venv inspect [-r ROOT]
```

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Select an existing workspace (overrides <code>[workspace] root</code> in the primary local INI).</p></dd>
</dl>

### `run`

Run Odoo in the foreground directly from the selected workspace.

- [`docker run`](#run) uses a one-off container (`docker compose run --rm --no-deps`). It does not publish service ports on the host or start dependencies. Use [`docker up`](#up) for normal browser access to Odoo.
- [`venv run`](#run) uses the existing virtualenv and generated `odoo-server.conf`. If HTTP is enabled and the port is free, Odoo listens directly on the configured host port.

PostgreSQL must already be running and accessible in both workflows. Press `Ctrl+C` to stop foreground execution. Stop any running Odoo service first if its ports or database operations would conflict.

**Usage**

```text
odoo-compose docker run [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
odoo-compose venv run [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#choosing-a-workspace-directory">choosing a workspace directory</a>).</p></dd>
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

- [`docker shell`](#shell) uses a one-off container.
- [`venv shell`](#shell) uses the existing virtualenv.

**Usage**

```text
odoo-compose docker shell [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
odoo-compose venv shell [ROOT|INI] [-r ROOT] [ODOO_ARGS...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#choosing-a-workspace-directory">choosing a workspace directory</a>).</p></dd>
<dt><code>ODOO_ARGS...</code></dt>
<dd><p>Additional options forwarded to Odoo.</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>
</dl>

### `psql`

Open PostgreSQL using the workspace database connection. Docker uses the running `db` service; Venv uses the local PostgreSQL client. Odoo does not need to be running.

**Usage**

```text
odoo-compose docker psql [ROOT|INI] [-r ROOT] [PSQL_ARGS...]
odoo-compose venv psql [ROOT|INI] [-r ROOT] [PSQL_ARGS...]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI.</p></dd>
<dt><code>PSQL_ARGS...</code></dt>
<dd><p>Arguments forwarded to psql after workspace options (use <code>--</code> if needed).</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>
</dl>

**Examples**

```bash
odoo-compose docker psql
odoo-compose venv psql -c "SELECT NOW();"
odoo-compose docker psql < script.sql
```

Both workflows use `-X` and `ON_ERROR_STOP=1` by default and return the psql exit status. SQL output goes to stdout, diagnostic messages to stderr. Use stdin for local SQL files in the Docker workflow. Additional psql arguments can override the connection defaults.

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
<dd><p>Optional workspace directory or local project INI (see <a href="#choosing-a-workspace-directory">choosing a workspace directory</a>).</p></dd>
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
<dd><p>Optional workspace directory or local project INI (see <a href="#choosing-a-workspace-directory">choosing a workspace directory</a>).</p></dd>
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

Back up the database as a PostgreSQL custom-format dump.

**Usage**

```text
odoo-compose docker backup-db [-r ROOT] [OUTPUT]
odoo-compose venv backup-db [-r ROOT] [OUTPUT]
```

**Arguments**

<dl class="cli-reference">
<dt><code>OUTPUT</code></dt>
<dd><p>Optional output path (relative paths use the current directory); defaults to <code>ROOT/odoo-backups/&lt;database&gt;_&lt;timestamp&gt;.dump</code>.</p></dd>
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

Use `--force` only if you want to replace an existing target database. Both restore and the default identity reset use PostgreSQL only, so you can restore a database before updating Odoo modules. Run [`neutralize`](#neutralize) separately if needed.

**Usage**

```text
odoo-compose docker restore-db [-r ROOT] [--force] [--copy|--move] BACKUP.dump
odoo-compose venv restore-db [-r ROOT] [--force] [--copy|--move] BACKUP.dump
```

**Arguments**

<dl class="cli-reference">
<dt><code>BACKUP.dump</code></dt>
<dd><p>Path to the PostgreSQL dump to restore (relative paths use the current directory).</p></dd>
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
# Restore a copy (default):
odoo-compose docker restore-db workspace/odoo-backups/pre-upgrade.dump
odoo-compose venv restore-db workspace/odoo-backups/pre-upgrade.dump

# Replace an existing target database:
odoo-compose venv restore-db --force workspace/odoo-backups/pre-upgrade.dump

# Preserve the original identity:
odoo-compose venv restore-db --move workspace/odoo-backups/pre-upgrade.dump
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
<dd><p>Optional archive path (relative paths use the current directory); defaults to <code>ROOT/odoo-backups/&lt;database&gt;_&lt;timestamp&gt;_filestore.tar.gz</code>.</p></dd>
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
<dd><p>Filestore archive to restore (relative paths use the current directory).</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>
<dt><code>--force</code></dt>
<dd><p>Allow replacing an existing filestore.</p></dd>
</dl>

**Examples**

```bash
odoo-compose docker restore-filestore workspace/odoo-backups/filestore.tar.gz
odoo-compose venv restore-filestore workspace/odoo-backups/filestore.tar.gz
```

### `restic`

Run Restic commands against the configured repository. Restic lets you create incremental filestore backups without storing duplicate data.

Local `RESTIC_REPOSITORY` paths (including `local:` repositories) and `RESTIC_PASSWORD_FILE` are resolved relative to CWD before execution. Remote repository URLs are passed through unchanged. In the native workflow, explicit `RESTIC_BIN` paths and the `POSTGRES_BIN` directory are also relative to CWD; when unset, Restic is first searched in `ROOT/bin/` and then through `PATH`; PostgreSQL tools are found through `PATH`. Forwarded Restic arguments retain their original meaning in the external process (workspace ROOT for Venv, container context for Docker).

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

Prepare a restored production database for development or testing, then run any custom neutralization SQL scripts you have configured.

For **Odoo 16.0+**, the command uses Odoo's built-in neutralization.

For **Odoo 13.0–15.0**, it uses compatibility neutralization of scheduled actions and outgoing/incoming mail servers.

**Usage**

```text
odoo-compose docker neutralize [ROOT|INI] [-r ROOT]
odoo-compose venv neutralize [ROOT|INI] [-r ROOT]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#choosing-a-workspace-directory">choosing a workspace directory</a>).</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>
</dl>

**Examples**

```bash
odoo-compose docker neutralize
odoo-compose venv neutralize
```

#### Workspace neutralization scripts

If you need to make additional changes to the database for your project, add custom SQL scripts to the configured [neutralization directories](#neutralize-1). The project layout uses `paths = ${project}/neutralize` by default:

```text
neutralize/
├── 01-delete-fetchmail-servers.sql
├── 02-disable-outgoing-mail-servers.sql
└── 03-set-ir-config-params.sql
```

You can keep common scripts and environment-specific scripts in separate directories. To select the directories you want to run, configure `[neutralize]` in `odoo-project.ini` and reapply it:

```ini
[neutralize]
paths =
    ${project}/neutralize/common
    ${project}/neutralize/testing
```

The command processes directories in the listed order and runs SQL files in filename order within each directory, without searching subdirectories. All explicitly configured directories must exist before neutralization starts. If `paths` is omitted and `ROOT/neutralize/` does not exist, or `paths` is explicitly empty, only standard/legacy neutralization runs. Execution stops at the first SQL error.

Neutralization scripts accept `${section:option}` references to the effective configuration (`workspace/odoo-project.ini` in the recommended layout), including `[vars]` references.
Each reference is inserted as a **quoted PostgreSQL text literal**—do **not** surround it with SQL quotes.

In `odoo-project.ini` (or [`odoo-project.override.ini`](#configuration-override-odoo-projectoverrideini)):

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

For a complete restore workflow, see [Working with production backups](#5-working-with-production-backups).

### `set-system-parameters`

Apply the [system parameters](#system_parameters) defined in `odoo-project.ini` to an existing Odoo database. The command creates missing parameters and updates existing ones, leaving other parameters unchanged. If no parameters are configured, it does nothing.

This works directly with PostgreSQL, without loading Odoo. Stop Odoo before applying the parameters and keep PostgreSQL running, so Odoo picks up the changes when it starts again.

**Usage**

```text
odoo-compose docker set-system-parameters [ROOT|INI] [-r ROOT]
odoo-compose venv set-system-parameters [ROOT|INI] [-r ROOT]
```

**Arguments**

<dl class="cli-reference">
<dt><code>ROOT|INI</code></dt>
<dd><p>Optional workspace directory or local project INI (see <a href="#choosing-a-workspace-directory">choosing a workspace directory</a>).</p></dd>
</dl>

**Options**

<dl class="cli-reference">
<dt><code>-r</code>, <code>--root</code> <i>ROOT</i></dt>
<dd><p>Override workspace selection.</p></dd>
</dl>

**Examples**

```bash
odoo-compose docker set-system-parameters
odoo-compose venv set-system-parameters
```

### `completion`

Generate shell-completion definitions. See [Shell autocompletion](#shell-autocompletion) for activation instructions.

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

## Project configuration reference

Supported INI sections (only `[odoo]` is required):

- [`[workspace]`](#workspace) — workspace location
- [`[vars]`](#vars) — reusable variables
- [`[virtualenv]`](#virtualenv) — Python and dependency settings
- [`[odoo]`](#odoo) — Odoo source settings
- [`[addons.<name>]`](#addonsname) — addon sources
- [`[docker]`](#docker) — Docker workflow and deployment settings
- [`[docker.share.<name>]`](#dockersharename) — host directory mounts
- [`[neutralize]`](#neutralize-1) — custom SQL script directories
- [`[config]`](#config) — Odoo server configuration
- [`[system_parameters]`](#system_parameters) — Odoo system parameters stored in the database

### General rules

- Explicit local project files can have any filename. [`setup`](#setup) saves the effective configuration as `ROOT/odoo-project.ini` for both workflows. See [choosing a workspace directory](#choosing-a-workspace-directory).
- `-i / --include` adds INI layers in order; later layers override earlier ones, including entire multiline values. Without a positional `ROOT|INI` or `--include`, setup automatically includes the optional [`odoo-project.override.ini`](#configuration-override-odoo-projectoverrideini).
- Use `${section:option}` for INI interpolation and `${vars:name}` for reusable values. Escape references with a backslash (e.g. `\${section:key}` or `\${project}`) to keep them literal.
- `-e / --extra-var KEY=VALUE` overrides or injects `[vars]` values.
- `-S / --set SECTION:KEY=VALUE` overrides or creates supported options. Structured sections accept documented keys only; `[config]` accepts standard Odoo options except `addons_path`, and `[system_parameters]` accepts arbitrary parameter names.
- Lists such as `requirements`, `constraints`, `build_constraints`, `requirements_ignore` and `paths` use multiline values.

### Configuration override (`odoo-project.override.ini`)

Keep shared settings in `odoo-project.ini` and machine-specific settings in the optional, Git-ignored `odoo-project.override.ini`.

Assume the following configuration files in the project directory:

```text
odoo-project.ini
odoo-project.override.ini
odoo-project.prod.ini
```

The following examples use Venv, but the same rules apply to Docker.

#### Automatic loading

```bash
odoo-compose venv setup
```

Loads:

- ✅ `odoo-project.ini`
- ✅ `odoo-project.override.ini`
- ❌ `odoo-project.prod.ini`

#### Explicit base configuration

```bash
odoo-compose venv setup odoo-project.ini
```

Loads:

- ✅ `odoo-project.ini`
- ❌ `odoo-project.override.ini`
- ❌ `odoo-project.prod.ini`

#### Explicit override

```bash
odoo-compose venv setup -i odoo-project.override.ini
```

Loads:

- ✅ `odoo-project.ini`
- ✅ `odoo-project.override.ini`
- ❌ `odoo-project.prod.ini`

#### Environment-specific configuration

```bash
odoo-compose venv setup -i odoo-project.prod.ini
```

Loads:

- ✅ `odoo-project.ini`
- ❌ `odoo-project.override.ini`
- ✅ `odoo-project.prod.ini`

#### Multiple configuration layers

```bash
odoo-compose venv setup -i odoo-project.override.ini -i odoo-project.prod.ini
```

Loads:

- ✅ `odoo-project.ini`
- ✅ `odoo-project.override.ini`
- ✅ `odoo-project.prod.ini`

Configuration layers are merged in the specified order, with later values taking precedence.

#### Configuration loading rules

- Automatic loading applies only to `setup`.
- The override file must be located next to the default `odoo-project.ini`.
- Specifying a positional `ROOT|INI` or `-i` disables automatic override loading.
- `--extra-var` and `--set` are applied after all configuration layers.
- Runtime commands and bundle restore do not load automatic overrides.

#### Separate project and workspace directories

A separate workspace directory is recommended. When the project and workspace directories are separate, the original project INIs remain unchanged. The merged configuration is saved to `workspace/odoo-project.ini`. Set `[workspace] root = workspace` in the shared `odoo-project.ini`.

```text
my-project/
├── odoo-project.ini
├── odoo-project.override.ini
└── workspace/
    └── odoo-project.ini
```

```bash
odoo-compose venv setup
```

Result:

- `odoo-project.ini` — unchanged.
- `odoo-project.override.ini` — unchanged.
- `workspace/odoo-project.ini` — contains the merged configuration.

#### Shared project and workspace directory

When the project and workspace share the same directory, the merged configuration is saved back to the original `odoo-project.ini`. Set `[workspace] root = .` or omit the workspace root.

```text
my-project/
├── odoo-project.ini
└── odoo-project.override.ini
```

```bash
odoo-compose venv setup
```

Result:

- `odoo-project.ini` — updated with the merged configuration.
- `odoo-project.override.ini` — unchanged.

### Built-in path variables

The following reserved variables expand to absolute host paths:

| Variable | Meaning |
| --- | --- |
| `${workspace}` | Selected workspace ROOT, including any CLI override |
| `${project}` | Directory containing the primary local INI (unavailable for a remote primary INI) |
| `${cwd}` | Current working directory at invocation |

Use these variables in INI values, include layers, `--set` and `--extra-var` (quote CLI references to prevent shell expansion). [`setup`](#setup) saves their resolved values in `ROOT/odoo-project.ini`, in place if it is also the source, and shows the values in its summary.

If you move a project or workspace, apply the source configuration again to update the absolute paths. Portable bundles do not automatically relocate external absolute paths. You can use `${project}` and `${cwd}` in `[workspace] root`, but not `${workspace}`, because the workspace location is not yet known.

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

`root` is an optional absolute path or a path relative to the primary local INI directory. CLI directory selection takes precedence; include layers, remote sources and subsequently loaded `ROOT/odoo-project.ini` files cannot redirect ROOT. See [choosing a workspace directory](#choosing-a-workspace-directory).

The section is omitted from `ROOT/odoo-project.ini` when it is separate from the source file, but preserved when both are the same file. Use `--root` to override ROOT; `[workspace]` is not a `--set` target.

### `[vars]`

Keep values you reuse in several settings here, so you can change them in one place. Override them with `-e / --extra-var KEY=VALUE` without editing the source INI:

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
odoo-compose venv setup odoo-project.ini --sync all --build -e branch=dev -e db=odoo_dev
```

### `[virtualenv]`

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

Use either `version` + `path` for local sources, or `version` with optional Git settings (`repo`, `branch`, `commit`, `shallow`).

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
path = ${project}/odoo
```

### `[addons.<name>]`

Define one section per addon source.

- `path` — local directory containing Odoo addons. Relative paths are resolved relative to `ROOT/`.
- `repo` — Git repository URL. Required for Git-managed addons.
- `branch` — Git branch to check out. Required for Git-managed addons.
- `commit` — optional Git commit. When set, the repository is pinned to that exact revision.
- `shallow` — whether to use a shallow clone. Default: `true`. Ignored when `commit` is set.
- `subdirectory` — optional directory containing Odoo addons, relative to the Git repository root. Default: `.` (repository root). Use `/` separators on every platform. The directory must exist when used. Absolute paths, parent traversal and paths resolving outside the repository are not allowed.

Use either `path` (without `subdirectory`) or `repo` + `branch` with optional Git settings. Each Git source is cloned into `ROOT/odoo-addons/<name>/`. The selected directory is added to `addons_path`; only its direct `requirements.txt`, if present, is collected and logged.

For example, `subdirectory = third-party/oca-web` in `[addons.oca-web]` selects `ROOT/odoo-addons/oca-web/third-party/oca-web`. A repository may be configured more than once with distinct addon source names, branches and subdirectories. See [Addon sources](#addon-sources).

### `[docker]`

- `project_name` — optional Docker Compose project name. If not specified, the saved name is reused or a unique name is generated from the workspace path and saved in the effective INI. Use lowercase letters, digits, hyphens and underscores, starting with a letter or digit.
- `base_image` — Docker image used as the base image in generated Dockerfiles. Default: `odoo:${odoo:version}`.
- `odoo_source` — selects the Odoo source for Docker. `image` uses Odoo from `base_image`; `workspace` uses the workspace Odoo source. Default: `image`.
- `postgres_version` — PostgreSQL major version used by the local Docker Compose database service. Default: `16`.
- `restic_version` — version of `restic/restic` in generated local and deploy Dockerfiles. Default: `0.19.1`. An explicitly set value must be a concrete version; empty values and `latest` are invalid.
- `mailpit_enabled` — enables a persistent Mailpit service in the local Docker workflow for SMTP and POP3 mail testing. Default: `false`. It does not affect the deploy build context.
- `mailpit_version` — version of `ghcr.io/axllent/mailpit` in local Compose. Default: `v1.31.3`. An explicitly set value must be a concrete version; empty values and `latest` are invalid.
- `mailpit_webui_port` — host port used for the Mailpit web UI. Default: `8025`. The internal Mailpit web UI port remains `8025`.
- `odoo_cpus`, `db_cpus`, `mailpit_cpus` — optional CPU limits for the respective Compose services; positive decimal CPU counts such as `0.5` or `2.0`.
- `odoo_mem_limit`, `db_mem_limit`, `mailpit_mem_limit` — optional memory limits for the respective Compose services; positive amounts such as `256m` or `4g`.

All Docker commands operating on an existing workspace validate the project name against the existing `compose.yaml` and abort on mismatch. Only [`setup`](#setup) and [`up`](#up) save the selected name. Changing `project_name` requires manual handling of existing containers and volumes.

Example:

```ini
[docker]
project_name = my-project
restart = no
postgres_version = 18
restic_version = 0.19.1
mailpit_enabled = true
mailpit_version = v1.31.3
mailpit_webui_port = 18025
odoo_cpus = 2.0
odoo_mem_limit = 4g
```

### `[docker.share.<name>]`

Use a separate section for each host directory you want Odoo to read and write inside the generated Docker Compose container.

- `source` — required host directory. Relative paths are resolved relative to `ROOT/`; absolute paths are preserved.
- `target` — required absolute path inside the Odoo container.

Create the host directory and set its permissions before starting Docker (`bind.create_host_path: false`).

Example:

```ini
[docker.share.exchange]
source = /mnt/nfs/exchange
target = /mnt/exchange
```

### `[neutralize]`

- `paths` — ordered, multi-line list of custom SQL script directories. Relative paths are resolved from workspace ROOT; absolute paths are supported. If omitted, defaults to `ROOT/neutralize/` (optional).

Example:

```ini
[neutralize]
paths =
    ${project}/neutralize/common
    ${project}/neutralize/testing
```

See the [neutralize command](#neutralize) for execution behavior.

### `[config]`

Standard Odoo server configuration options. Venv generates `ROOT/odoo-configs/odoo-server.conf` even without this section; Docker does not generate that file.

- `addons_path` is generated automatically and must not be set here.
- `data_dir` can override the default data directory.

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

### `[system_parameters]`

Set Odoo system parameters stored in the database, rather than server options in `[config]`. For example:

```ini
[system_parameters]
web.base.url = https://example.com
web.base.url.freeze = True
report.url = http://127.0.0.1:8069
```

Use lowercase parameter names and text values. An empty value sets an empty string; it does not delete the parameter. INI variables, configuration layers and `setup --set system_parameters:KEY=VALUE` work as usual.

After changing your project configuration, run [`setup`](#setup) to refresh the effective INI, then [`set-system-parameters`](#set-system-parameters) to apply the settings. Neither setup nor update changes these database parameters automatically. All configured parameters are applied in a single transaction.

Keep sensitive values in a local configuration layer. System parameter values are hidden in configuration logs, but are stored in the effective INI. The `[system_parameters]` section is not included in portable bundles; configure it separately on the target machine.

---

## Running tests

From the tool repository root, with [uv](https://docs.astral.sh/uv/) installed:

```bash
uv run pytest                         # All available tests
uv run pytest -m "not integration"    # Fast tests only
uv run pytest -m integration          # Integration tests only
uv run pytest tests/test_git.py       # Specific test file
```

Integration tests use Docker to prepare Odoo and PostgreSQL automatically.
Unavailable platform-specific tests are reported as `SKIP`.
GitHub Actions uses the same pytest commands. See [tests/README.md](tests/README.md).
