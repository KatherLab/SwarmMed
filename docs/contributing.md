---
icon: material/source-pull
title: Contributing
description: How to set up a development environment, follow the code style, run the tests and submit changes to SwarmMed.
---

# Contributing

This page is for developers who want to change SwarmMed. It covers the
development set-up, the repository layout, code style, tests, the documentation
build and how to submit a change. SwarmMed consists of SwarmMedHub, a Django web
interface, and the `swarmed` CLI. Both live in this repository.

## :material-bug-outline: Report issues and propose changes { #report-issues-and-propose-changes }

* Open a [GitHub issue](https://github.com/KatherLab/SwarmMed/issues) for bugs
  and feature requests. The repository provides bug report and feature request
  templates.
* For larger changes, open an issue first to discuss the approach.
* Do not report security vulnerabilities in a public issue. Follow
  [SECURITY.md](https://github.com/KatherLab/SwarmMed/blob/main/SECURITY.md)
  instead.

## :material-laptop: Set up a development environment { #set-up-a-development-environment }

1. Fork the repository and clone your fork.
2. Install uv, Python 3.12 and the Python dependencies into `.venv`, then add the
   development tools (Ruff, pytest and the other packages of the `dev` extra),
   which `make install` leaves out:

    ```bash
    make install
    uv pip install -e '.[dev]'
    ```

    `make install` runs `uv pip install -e .`, which resolves the versions in
    `pyproject.toml` and does not read `uv.lock`.

3. Install the frontend dependencies and build the assets:

    ```bash
    npm install
    npm run build
    ```

4. Create `.env` and start the Docker stack. `make start` also creates the
   secrets, the PgBouncer configuration and the TLS certificates:

    ```bash
    make env
    make start
    ```

5. Create an admin user. The app container applies the migrations each time it
   starts. After you change a model, `make migrate` creates the missing
   migration files and applies them:

    ```bash
    make superuser
    make migrate      # only after model changes
    ```

See [Installation](installation.md) for the full set-up and the configuration
variables.

### Day-to-day commands

| Command | What it does |
|---|---|
| `make logs` | Follow the logs of the `app` and `celery_worker` services |
| `make stop` | Stop the Docker services |
| `make shell` | Open a Django shell in the app container |
| `make venv` | Open a shell with `.venv` activated |
| `docker restart celery_worker` | Restart the Celery worker after you change a task in a `tasks.py` |

To rebuild CSS and JavaScript while you edit them, run these in separate
terminals:

```bash
npx tailwindcss -i ./static/assets/style.css -o ./static/dist/css/output.css --watch
npx webpack --watch
```

## :material-folder-outline: Repository layout { #repository-layout }

| Path | Contents |
|---|---|
| `apps/` | The Django apps (see below) |
| `core/` | Project settings (`core/settings/`), Celery set-up and root URLs |
| `swarmed_cli/` | The `swarmed` command-line interface |
| `swarmmed_explain/` | Explainability methods and bundle handling |
| `templates/` | HTML templates, organized by app |
| `static/` | Source CSS and JavaScript before bundling |
| `scripts/` | Set-up and maintenance scripts, for example `setup_env.py` and the certificate scripts |
| `infrastructure/` | Configuration for Certbot, MinIO, nginx, PgBouncer and PostgreSQL |
| `examples/` | Task templates and example data splits |
| `experiments/` | Code for the validation runs, for example `experiments/duke_mst_cli/` |
| `docs/` | This documentation (MkDocs) |

The Django apps in `apps/`:

| App | Responsibility |
|---|---|
| `common` | Shared models, middleware, utilities, and tests for the CLI and installation |
| `home` | Dashboard, statistics and overview cards |
| `users` | Authentication, profiles and roles (Admin, Developer, User) |
| `project` | Projects and the import of training code and requirements |
| `data` | Datasets, S3 storage integration and data validation |
| `network` | Provisioning and starting swarm networks with Docker |
| `training` | Job submission to NVIDIA FLARE, status tracking and log streaming |
| `results` | Result synchronization from S3 and visualization runs |
| `logs` | Project-specific logs stored in the database |
| `communication` | Messages between project participants |
| `backup` | Encrypted database and media backup and restore |

The apps are on the Python path under their short names, so you refer to them as
`network`, `training` and so on, not `apps.network`.

## :material-format-align-left: Code style { #code-style }

* Follow PEP 8. Ruff checks style, imports and docstrings, with the
  configuration in `pyproject.toml` (line length 88, Google-style docstrings).
  Run it before you commit:

    ```bash
    .venv/bin/ruff check . --fix
    ```

* Give public functions and classes a docstring. Test files and migrations are
  exempt.
* Add type hints where they help.
* Explain the reasoning in comments where the code touches Celery tasks, NVIDIA
  FLARE or S3.
* Prefer explicit, readable code over compact tricks.
* Use Tailwind CSS utility classes for styling and keep components responsive
  and accessible.

### Security scans

Run these scans before you open a pull request:

```bash
bandit -r apps core manage.py -f json -o bandit_report.json
snyk test --json-file-output=snyk_report.json
snyk code test --json-file-output=snyk_code_report.json
```

## :material-test-tube: Run the tests { #run-the-tests }

The Django tests run inside the app container. Pass an app or a module as the
label:

```bash
docker exec -w /app swarmmedhub python3 manage.py test <app>.<module>
```

For example:

```bash
docker exec -w /app swarmmedhub python3 manage.py test network.test_failover
docker exec -w /app swarmmedhub python3 manage.py test common
```

The explainability package has its own tests, which need no database. Run them
on the host:

```bash
.venv/bin/python -m pytest swarmmed_explain/tests -q
```

Add tests for your change in the app you modify, either in its `tests.py` or in a
`test_<topic>.py` module. Make sure all existing tests pass before you open a
pull request.

## :material-book-open-page-variant-outline: Build the documentation { #build-the-documentation }

The documentation is an MkDocs Material site. The pages are in `docs/` and the
navigation is in `mkdocs.yml`.

```bash
make docs-serve   # live preview at http://localhost:9999
make docs-build   # static site in _build/
```

Use relative links between pages (`networking.md#section`) and check that the
build reports no broken links.

## :material-source-pull: Submit a pull request { #submit-a-pull-request }

1. Create a branch from `main`, for example `feature/short-description`.
2. Make atomic commits with descriptive messages.
3. Run Ruff, the security scans and the tests for the apps you changed.
4. Update the documentation if the change affects users or operators.
5. Push the branch and open a pull request against `main`. Fill in the pull
   request template: what changed, why, and how you tested it.
