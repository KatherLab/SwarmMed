# Contributing to SwarmMed

Welcome! We are thrilled that you are interested in contributing to SwarmMed. This repository contains the SwarmMedHub web interface together with the local `swarmed` CLI for decentralized data management and collaborative training via Swarm Learning (NVIDIA FLARE).

This guide will help you get onboarded and explain how to contribute effectively.

## 🚀 Getting Started

1.  **Fork the repository** on GitHub.
2.  **Clone your fork** locally:
    ```bash
    git clone https://github.com/KatherLab/SwarmMed.git
    cd SwarmMed
    ```
3.  **Set up your environment**:
    - Run `make install` to install uv (if needed), Python 3.12 and the Python dependencies into `.venv`.
    - Add the development tools (Ruff, pytest): `uv pip install -e '.[dev]'`
    - Install frontend tools: `npm install`
4.  **Prepare the application stack**:
    - `make start` (builds the Docker services and brings the stack online)
    - Stop the stack when you are done: `make stop`
5.  **Create an admin account**:
    - `make superuser` to create an admin account
    - The app container applies migrations when it starts. After a model change, `make migrate` creates and applies the new migrations.

The full guide, including how to run the tests, is in [docs/contributing.md](docs/contributing.md).

## 🛠 Development Workflow

### During Development

When working locally, ensure your virtual environment is active:
```bash
source .venv/bin/activate
# To exit:
deactivate
```

### Frontend Development (CSS & JS)

To change CSS files locally and see changes in real-time, run these commands in a new terminal:
```bash
npm install
npm run build
npx tailwindcss -i ./static/assets/style.css -o ./static/dist/css/output.css --watch
npx webpack --watch
```

### When Changing Tasks

If you modify any Celery tasks in `tasks.py`, you **must** restart the worker to apply the changes:
```bash
docker restart celery_worker
```

## 🏗 App Structure

The project follows a modular Django architecture. Project settings, Celery initialization and root URLs are in `core/`. Each specific functionality is encapsulated in an app within the `apps/` directory. The apps are on the Python path under their short names, so refer to them as `network`, `training` and so on, not `apps.network`:

| App | Description |
| :--- | :--- |
| **`common`** | Shared models, middleware, utilities, and tests for the CLI and installation. |
| **`home`** | Main dashboard, statistics aggregation, and overview cards. |
| **`users`** | User authentication, profiles, and role-based access control (Admin, Developer, User). |
| **`project`** | Collaborative project management and code/requirement script imports. |
| **`data`** | Management of datasets, S3 storage integration, and data validation. |
| **`network`** | Infrastructure provisioning for Swarm networks using Docker. |
| **`training`** | Job submission to NVIDIA FLARE, status tracking, and real-time log streaming. |
| **`results`** | Synchronization of training results from S3 and automated visualization runs. |
| **`logs`** | Centralized, project-specific logging stored in the database. |
| **`communication`**| Internal messaging system for project participants. |
| **`backup`** | Encrypted database and media backup and restore. |

## 📜 Coding Guidelines

To maintain a clean and readable codebase, we strictly follow these rules:

### 1. PEP 8 Compliance
All Python code must adhere to [PEP 8](https://peps.python.org/pep-0008/) standards. We use **Ruff** for linting and automatic fixes:

```bash
.venv/bin/ruff check . --fix
```

### 2. Security Scans
We prioritize security. Please run these scans before submitting a Pull Request:

- **Snyk** (Dependency & Code Vulnerabilities):
  ```bash
  snyk test --json-file-output=snyk_report.json
  snyk code test --json-file-output=snyk_code_report.json
  ```
- **Bandit** (Common Python Security Issues):
  ```bash
  bandit -r apps core manage.py -f json -o bandit_report.json    
  ```

### 3. Documentation & Style
We prioritize a "soft onboarding" experience. 
- **Docstrings:** Every module, class, and function must have a clear docstring explaining its purpose.
- **Comments:** Add detailed inline comments explaining the *logic* (the "why"), especially for complex infrastructure code (S3, NVFlare, Celery).
- **Simplicity:** Prefer readable, explicit code over "clever" one-liners.

### 4. Testing
Proactively add unit tests in the app you are modifying, either in its `tests.py` or in a `test_<topic>.py` module. Run them in the app container, for example:

```bash
docker exec -w /app swarmmedhub python3 manage.py test network.test_failover
```

Ensure all existing tests pass before submitting a Pull Request.

## 📥 How to Contribute

1.  **Branching**: Create a feature branch from `main`: `git checkout -b feature/amazing-feature`.
2.  **Commits**: Use descriptive, atomic commit messages.
3.  **Push**: Push your branch: `git push origin feature/amazing-feature`.
4.  **Pull Request**: Open a PR against the `main` branch. 

## 🆘 Need Help?

If you have questions or get stuck, feel free to open an Issue on GitHub. We are here to help!

Thank you for helping us make **SwarmMed** better!
