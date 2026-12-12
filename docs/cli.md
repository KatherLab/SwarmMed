---
icon: material/console
title: CLI
description: How to run the swarmed command-line interface on a SwarmMedHub host and use it for projects, data, networks, training and results.
---

# CLI

`swarmed` is the command-line interface (CLI) to SwarmMedHub. It calls the same Django services as the [web interface](web-interface.md) and uses the same database records, object storage, Celery tasks and current project and network. This page is for operators and researchers who prefer scripts to the browser. It covers how to run the CLI, how output and exit codes work, a complete workflow and the full command tree.

## :material-target: Scope { #scope }

- The CLI runs on the SwarmMedHub host, either in the application container or directly on the host. It is not a client for a remote Hub. From macOS or Windows workstations, use it over SSH on the host.
- It is tested on Linux hosts ([Operating systems](operating-systems.md)).
- It covers the executable workflow: projects, data, networks, training and results. User management, the log viewer, reviewing explanations and backups exist only in the web interface.
- It performs no authentication. It acts as the user it is given, so anyone who can run commands on the host or in the application container can act as any user ([Security controls](security-controls.md#access-control-rbac)).

## :material-console-line: Running the CLI { #running-the-cli }

### In the application container

Run the CLI as a Python module in the application container (`swarmmedhub`), where the repository is mounted at `/app`:

```bash
docker exec -w /app swarmmedhub python3 -m swarmed_cli.main --help
```

From the repository directory, `docker compose exec app python3 -m swarmed_cli.main …` is equivalent. Always call the module with `python3 -m`. The `swarmed` command installed in the image cannot import the package from the mounted repository.

The examples on this page write `swarmed` for that command. To type them as shown, define a shell function:

```bash
swarmed() { docker exec -w /app swarmmedhub python3 -m swarmed_cli.main "$@"; }
```

Keep these points in mind when the CLI runs in the container:

- **Paths** are resolved inside the container, whose working directory `/app` is the repository directory. Files for `--code-dir`, `data import`, `--package`, `--out` and `--dir` must lie inside the repository directory on the host, for example `./demo-code` or `tmp/startup.zip`.
- **Environment variables** for one command are passed with `docker exec -e`, for example `docker exec -e SWARMMEDHUB_SWARM_ROUNDS=2 -w /app swarmmedhub python3 -m swarmed_cli.main training start …`. `training start` builds and submits the job in the CLI process, so such variables apply. `network start` hands the start to the Celery worker. Variables that control how a network starts, such as client-only mode, must therefore be set for the worker ([Networking](networking.md)).
- **File ownership.** The CLI runs as root in the container, while the web interface and the Celery worker run as `appuser`. Files the CLI writes into `workspaces/`, such as an imported network or a training job, are handed to `appuser`. Anything that cannot be handed over is named in a warning in the Hub's log. If the worker reports that it cannot make a start script executable, restart it with `docker compose restart celery_worker`. At start, it hands `workspaces/` to `appuser`.

!!! warning "Do not run `uv` inside the container"
    `/app` is the host's repository directory. Inside the container, uv treats the host's `.venv` as broken, deletes it and creates an empty one owned by root.

### Running on the host

`make install` also installs a `swarmed` command into the host's `.venv`. Run it from the repository directory:

```bash
uv run swarmed --help
```

The generated `.env` names the database `postgres`, Redis `redis` and the object store `https://minio:9000`. These names resolve only inside the Docker network. Since release 1.0.1, the CLI detects that it runs outside a container. For each name that does not resolve, it uses the port the stack publishes on the host instead (`swarmed_cli/bootstrap.py`):

| Service | Address used on the host |
|---|---|
| Database | `127.0.0.1`, on `POSTGRES_HOST_PORT` or, if that is not set, the port that `docker port postgres` reports |
| Redis | `127.0.0.1` |
| Object store | `https://<DOCKER_HOST_IP>:9000`. If `DOCKER_HOST_IP` is not `127.0.0.1` or `localhost`, certificate checks for the object store are also switched off (`SWARMMEDHUB_S3_VERIFY=false`) unless you set that variable yourself. |
| Internal CA | `.secrets/certs/internal/ca.crt`, for each of `CA_CERT_PATH`, `DB_SSLROOTCERT`, `REQUESTS_CA_BUNDLE`, `SSL_CERT_FILE` and `AWS_CA_BUNDLE` that is unset or names a missing file |

Values you set yourself are kept. The stack must be running. On the host, paths refer to the host's file system, and the default acting user is your login name.

### Acting user

The CLI acts as the first of these that is set:

1. `--user USERNAME`
2. the environment variable `SWARMED_USER` (in the container, pass it with `docker exec -e SWARMED_USER=<name> …`)
3. the operating-system user name: your login name on the host, `root` in the container

If no SwarmMedHub user with that name exists, the command exits with a validation error.

## :material-export: Output and exit codes { #output-and-exit-codes }

Every command accepts `--json` and then prints one JSON envelope, also for usage errors such as a missing option:

```json
{
  "ok": true,
  "command": "project list",
  "result": {},
  "warnings": [],
  "errors": []
}
```

| Exit code | Meaning |
|---|---|
| `0` | Success |
| `1` | Unexpected failure, or interrupted |
| `2` | Usage or validation error, an unknown user, project, network or job, or a missing permission |

## :material-rocket-launch-outline: Workflow quickstart { #workflow-quickstart }

The steps below follow the same order as the web interface. Replace `alice` and the UUIDs with your own values. Once a project and network are selected with `use`, you can leave out `--project` and `--network`.

### 1. Create a project from a code directory

`training.py` is required at the root of `--code-dir`. These optional root-level files are picked up automatically: `requirements.txt`, `validation.py`, `visualization.py`, `results_visualization.py` and `explainability.py`. Other files in the directory are imported as training code.

```bash
swarmed project create \
  --user alice \
  --title "Demo Project" \
  --description "CLI workflow" \
  --code-dir ./demo-code
```

Add members with `--member <USER_ID>`, once per member. The ID is the **User ID** shown on the member's **User Settings** page. An ID that matches no user is skipped with a warning in the Hub's log, not on the command line. Only the project's author can run `project update`.

### 2. Select the current project

```bash
swarmed project use --user alice <PROJECT_UUID>
```

### 3. Import data

```bash
swarmed data import \
  --user alice \
  --project <PROJECT_UUID> \
  --dest incoming \
  ./data/patients.csv ./data/images
```

A file is stored under its name. Each file in a directory is stored under `<directory name>/<path inside the directory>`. `--dest` puts everything below that folder, so the example stores `incoming/patients.csv` and `incoming/images/...`. Files whose extension is not in `ALLOWED_EXTENSIONS` are skipped.

For the templates' per-site layout, import the `fl-client-k` folders themselves and leave out `--dest`. The keys then start with `fl-client-k/`, where the clients look ([Templates](templates.md#command-line)).

### 4. Run optional data checks

```bash
swarmed data validate --user alice --project <PROJECT_UUID>
swarmed data visualize --user alice --project <PROJECT_UUID> --wait
```

### 5. Create or import a network

One site creates the network and exports its startup package. The other sites import that package.

**Local test network.** All participants run on this host. `--clients N` sets the number of clients (default 2).

```bash
swarmed network create \
  --user alice \
  --project <PROJECT_UUID> \
  --name "Local Test" \
  --local-test
```

**Provisioned network.** Give one `--participant NAME=IPv4` per site:

```bash
swarmed network create \
  --user alice \
  --project <PROJECT_UUID> \
  --name "Hospital Swarm" \
  --participant site-a=100.64.0.10 \
  --participant site-b=100.64.0.11
```

- Each participant's IPv4 address must stay assigned to that site's host for the study ([Networking](networking.md#addressing)).
- Without `--server-ip`, the FL server's address is this host's overlay address (NetBird or Tailscale). The command fails if the overlay is not connected or the overlay helper's report is stale. With `SWARMMEDHUB_OVERLAY=none`, the default is the first usable address in `SWARMMEDHUB_LOCAL_ADDRESSES`.
- `--server-ip` must be a usable IPv4 address. A host name, an IPv6 address or a loopback address is an error.
- This host is added as a training client, named after its `SWARMMEDHUB_HOSTNAME` or, if that is unset, a generated name that the Hub keeps. On a host that only runs the FL server, add `--no-local-client`:

```bash
swarmed network create \
  --user alice \
  --project <PROJECT_UUID> \
  --name "Hospital Swarm" \
  --server-ip 100.64.0.1 \
  --participant site-a=100.64.0.10 \
  --participant site-b=100.64.0.11 \
  --no-local-client
```

**Export the startup package** for the other sites:

```bash
swarmed network export-package --user alice <NETWORK_UUID> --out tmp/startup-kits.zip
```

Without `--out`, the package is written to the current directory (the repository directory in the examples on this page) as `<network name>_startup_kits.zip`, with spaces in the name replaced by `_`. The command also prints the network fingerprint, the SHA-256 of the package's `manifest.json`, as 16 groups of four characters. With `--json`, `result.package_fingerprint` gives it as plain hex and `result.package_sha256` gives the SHA-256 of the file written.

- Read the fingerprint out to every other site by phone or video call, not through the channel that carries the package ([Verifying the startup package](networking.md#verifying-the-startup-package)).
- Export before the network first starts. A later export from a Hub at which a site's FL client ran also carries that site's job folders, with models and round-start checkpoints, to every Hub that imports it. As long as the kits do not change, exporting again gives the same file.
- At a Hub that imported a single site's kit, the command exits with code 2. Only a Hub that holds every site's kit can export the package.

!!! danger "The startup package is the study's master credential"
    The package contains every participant's private key, the FL server's private key and, for each site, an admin identity with NVIDIA FLARE's `project_admin` role, which may run code at every site. Write it to a path that git ignores, such as `tmp/`. Move it only over an encrypted, authenticated channel, and delete copies once they are imported ([Key custody](threat-model.md#key-custody-what-the-startup-package-contains)).

**Import a startup package** at every other site:

```bash
swarmed network import \
  --user alice \
  --project <PROJECT_UUID> \
  --name "Imported Network" \
  --package tmp/startup-kits.zip \
  --expect-fingerprint '<the fingerprint the coordinating site read out>'
```

The import checks every file before it writes anything. A refused import exits with code 2, names the first offending file and writes nothing. The import is refused when:

- a file does not match the package's manifest, or an entry has an absolute path, `..` or a symbolic link.
- the project's or the network's folder in `workspaces/` is a symbolic link.
- `--expect-fingerprint` is given and the package has another fingerprint or none. Spaces, colons, dashes and case in the value are ignored. An empty value is an error, so a script that passes an unset variable cannot import an unchecked package.

Without `--expect-fingerprint`, compare the printed fingerprint with every other site. A package exported by SwarmMed 1.0.4 or earlier has no manifest and is imported with a warning. When the package is a single site's kit with a manifest, the command names that site (`result.package_site` with `--json`) and warns if `SWARMMEDHUB_LOCAL_PARTICIPANT` names another site.

`network show` and `network status` report `package_fingerprint` and `package_sha256` of the package this Hub last exported or imported, and `root_ca_sha256`, the root CA certificate's fingerprint as `openssl x509 -noout -fingerprint -sha256` prints it.

### 6. Select and start the network

```bash
swarmed network use --user alice <NETWORK_UUID>
swarmed network start --user alice <NETWORK_UUID> --wait
```

`--wait` returns when this Hub's FL containers run or the start has failed. It exits with code 2 if the network ends in the `ERROR` state. The sites join the FL server afterwards. `swarmed network status` at the Hub that runs the server shows which sites have joined.

!!! warning "Participating sites start in client-only mode"
    At a participating site, set client-only mode for the worker, and the site's name for the worker and the `app` service, before you start the network. Otherwise the start also launches a copy of the FL server from the imported package. A coordinating host that does not train uses server-only mode. [Networking](networking.md) describes both.

While this Hub is switched to an FL server that another site started (`network failover` without `--start-server`), `network start` starts neither the Hub's own FL server nor, outside client-only mode, an FL client. The network ends in `ERROR` and its log says why. With `--wait`, the command exits with code 2 and names the server the Hub uses ([Server failover](server-failover.md#when-the-hub-that-ran-the-server-comes-back)).

### 7. Start and watch training

```bash
swarmed training start --user alice --network <NETWORK_UUID>
swarmed training watch --user alice <JOB_UUID>
```

- The network must be running on this Hub.
- The job is not submitted if the project's stored code has no `training.py`, for example while the object store is unavailable.
- The number of rounds comes from `SWARMMEDHUB_SWARM_ROUNDS` (pass it with `docker exec -e`), else from `SWARM_ROUNDS` in `training.py`, else 10 ([Code bundle reference](code-bundle-reference.md#training-scripts-nvflare)). Every site's copy of the job records it in `config/swarmmed_run.json`, so `training resume` finds it at any site.

**Naming a job.** `training status`, `watch`, `stop`, `checkpoints` and `resume` accept this Hub's record `identifier`, the FLARE job ID (`flare_job_uuid` in `training list`), or the first 8 or more characters of the FLARE job ID if no other job starts with them. Anything else exits with code 2. If several jobs match, the command lists them and asks for more characters. A command given a job never acts on another one. Without a job, `training status` and `training stop` take the network's latest job, whatever its status, so always name the job you want to stop.

**Stopping a job.** `training stop` records the job as stopped only when the FL server accepts the abort or answers that the job has already finished. A job whose record had already ended keeps its status.

- If the server refuses the abort or does not answer, the command exits with code 2 with `The FL server did not abort job <id>:` and the server's answer. The record stays as it was.
- If the admin call raises an error saying the job is `not running`, an `invalid job id` or `no such job`, the Hub records the job as completed, whatever its previous status (`apps/training/services.py`).
- If the Hub cannot reach the server at all, the command exits with code 1 with `Unexpected failure: cannot connect to FLARE admin API`. The record stays as it was.

**Stop Training** on the Training page behaves the same way.

!!! note "Expected errors after a stop"
    NVIDIA FLARE's abort leaves lines that look like faults: `ERROR` lines and `RuntimeError` tracebacks (`request to abort the job`) in a site's job log, and `ERROR` lines at the FL server that say `failed to end workflow controller`, one with `FATAL_SYSTEM_ERROR`.

**Which record to trust.** A training site's Hub takes a job's end from its own FL client's log. It can record a job the server aborted as completed, or a stopped job as failed. Rely on the record at the Hub that ran the job's FL server. For a stopped job, rely on the record at the Hub where `training stop` ran, because the FL server's log can make a stopped job look failed too.

**Stalled jobs.** When the Hub's job monitor flags a running job as stalled, for example because a site dropped out, `training status`, `list` and `watch` print a `warning:` line. With `--json`, the warning is in `warnings` and in the job's `stall_warning`, next to `last_round_at` ([Server failover](server-failover.md#when-a-site-drops-out)).

### 8. Sync and export results

```bash
swarmed results sync --user alice --project <PROJECT_UUID>
swarmed results list --user alice --project <PROJECT_UUID>
swarmed results export \
  --user alice \
  --project <PROJECT_UUID> \
  --job <JOB_UUID> \
  --out ./results
```

`results sync` works on a whole project and takes no job.

### 9. Run results visualization

```bash
swarmed results visualize \
  --user alice \
  --project <PROJECT_UUID> \
  --job <JOB_UUID> \
  --wait
```

### 10. Explain the model's predictions

`results explain` runs the project's `explainability.py` for a job in the Hub sandbox ([Explainability](explainability.md#in-swarmmedhub)). With `--wait`, it returns once the run has finished.

```bash
swarmed results explain \
  --user alice \
  --project <PROJECT_UUID> \
  --job <JOB_UUID> \
  --wait --timeout 1200
```

- `success` says whether explanations were stored, and `error_message` says why not.
- Starting a run cancels the job's pending or running runs that you may stop: your own, or every run if you are the project author. While another member's run of the same job is pending or running, the command is refused with exit code 2, unless you are the project author.
- The script output of a run that stored explanations is not shown here, because it can hold model output. `output_hidden` says whether there was any. The output of a run that stored nothing is shown.

`results explanations` lists the job's explanation runs and the cases of the newest run with stored explanations. `--run <RUN_UUID>` picks another run. For each case it shows the case ID, label, prediction, score, outcome, details, panels and each reviewer's latest review. `--reviews` lists every review. `--out` writes the run's bundle (`cases.json` and PNG files) to a new or empty folder.

```bash
swarmed results explanations --user alice --project <PROJECT_UUID> --job <JOB_UUID>
swarmed results explanations --user alice --project <PROJECT_UUID> --job <JOB_UUID> \
  --out ./explanations
```

!!! note "Listing ends blinded review"
    Listing or exporting a run counts as seeing the model output. Your later reviews of that run are not recorded as blinded.

`results explain-import` stores a bundle produced elsewhere, for example by `python -m swarmmed_explain.run_local` on a GPU machine at the site, or by `experiments/duke_mst_cli/explain/export_hub_bundle.py`:

```bash
swarmed results explain-import \
  --user alice \
  --project <PROJECT_UUID> \
  --job <FLARE_JOB_UUID> \
  --dir /app/tmp/explanations
```

The folder is checked like sandbox output: only the fixed file names, regular files, size limits, strict JSON, and every PNG decoded and re-encoded. A bundle that breaks a rule is rejected with exit code 2 and nothing is stored. The path is read by the process that runs the CLI. In the container, a folder copied to the repository's `tmp/` is at `/app/tmp/`. If the job has neither a training record nor result files, the Results page does not list it, and the command warns that the explanations are only reachable through `results explanations`.

### 11. Recover from the loss of the FL server

If only the FL server stopped and its host is still there, stop and start the network at the coordinating Hub, then resume the run ([Restarting the server](server-failover.md#restarting-the-server-where-it-ran)). A site whose FL client has stopped too, for example after a host restart, starts it again with `swarmed network start --user alice <NETWORK_UUID> --wait`.

If the FL server's host or its network is lost, switch every site to a standby server:

```bash
# at the standby site
swarmed network failover --user alice <NETWORK_UUID> --server-host <STANDBY_ADDRESS> --start-server --wait
# at every other site, and at the coordinating Hub when it comes back
swarmed network failover --user alice <NETWORK_UUID> --server-host <STANDBY_ADDRESS> --wait
# at one training site, for example the standby
swarmed training checkpoints --user alice <JOB_UUID> --network <NETWORK_UUID>
swarmed training resume --user alice <JOB_UUID> --network <NETWORK_UUID>
```

- `<JOB_UUID>` is the interrupted job's FLARE job ID, which is the same at every site (`flare_job_uuid` in `training list`).
- The interrupted job cannot continue on another server. `training resume` starts a new job at the interrupted round from the newest checkpoint at the site. The Hub needs no record of the job. It finds the job by its folder in the network's workspace.
- With `--json`, `training checkpoints` also gives `network_identifier`, `found_by` (`record`, `job folder` or `newest checkpoint`), `total_rounds` and `total_rounds_from` (`null` and empty when unknown). `job_identifier` is `null` when the Hub has no record of the job.
- For a run started before SwarmMed 1.0.6, add `--rounds <TOTAL>` (1 to 100000) unless this Hub ran the run's FL server.
- The resumed job carries the checkpoint, so over slow links it may need longer FLARE timeouts. `training resume` warns about this unless `SWARMMEDHUB_FLARE_ADMIN_TIMEOUT` is set in its environment ([Resuming over a slow link](server-failover.md#resuming-over-a-slow-link)).

[Server failover](server-failover.md) explains each command and what must be in place beforehand.

## :material-file-tree-outline: Command tree { #command-tree }

Every command also accepts `--user`, `--json` and `--help`. `--wait` waits for a terminal state, polling every `--interval` seconds (default 2) for at most `--timeout` seconds (no limit by default). When `--timeout` expires, the command prints the current state and exits 0. Except for `network start` and `network failover`, a run that fails or is cancelled also exits 0, so check `status` or `success` in the output. Arguments in angle brackets are positional. Square brackets mark optional ones.

| Command | Arguments and options |
|---|---|
| `project create` | `--title` (required), `--description`, `--member` (repeatable), `--code-dir` (required) |
| `project list` | |
| `project show` | `<project>` |
| `project use` | `<project>` |
| `project update` | `<project>`, `--title`, `--description`, `--member` (repeatable, replaces all members), `--code-dir` |
| `data import` | `<source> …`, `--project`, `--dest` |
| `data ls` | `[prefix]`, `--project` |
| `data export` | `<path>`, `--project`, `--out` (required) |
| `data mv` | `<source> <destination>`, `--project` |
| `data rm` | `<path>`, `--project` |
| `data validate` | `--project`, `--wait`, `--interval`, `--timeout` |
| `data visualize` | `--project`, `--wait`, `--interval`, `--timeout` |
| `network create` | `--project`, `--name` (required), `--description`, `--participant NAME=IPv4` (repeatable), `--server-ip`, `--local-test`, `--clients` (default 2, local test only), `--no-local-client` |
| `network import` | `--project`, `--name` (required), `--description`, `--package` (required), `--expect-fingerprint` |
| `network list` | `--project` |
| `network show` | `<network>` |
| `network use` | `<network>` |
| `network export-package` | `<network>`, `--out` |
| `network start` | `<network>`, `--wait`, `--interval`, `--timeout` |
| `network stop` | `<network>`, `--wait`, `--interval`, `--timeout` |
| `network status` | `<network>` |
| `network failover` | `<network>`, `--server-host` (required), `--start-server`, `--wait`, `--interval`, `--timeout` |
| `training start` | `--network` |
| `training list` | `--project`, `--network` |
| `training status` | `[job]`, `--network` |
| `training watch` | `<job>`, `--network`, `--interval` (default 5), `--timeout` |
| `training stop` | `[job]`, `--network` |
| `training checkpoints` | `[job]`, `--network` |
| `training resume` | `[job]`, `--network`, `--checkpoint`, `--start-round`, `--rounds`, `--force` |
| `results sync` | `--project` |
| `results list` | `--project`, `--job` |
| `results export` | `--project`, `--job` (required), `--out` (required) |
| `results visualize` | `--project`, `--job` (required), `--wait`, `--interval`, `--timeout` |
| `results explain` | `--project`, `--job` (required), `--wait`, `--interval`, `--timeout` |
| `results explanations` | `--project`, `--job` (required), `--run`, `--out`, `--reviews` |
| `results explain-import` | `--project`, `--job` (required), `--dir` (required) |

For `training checkpoints` and `training resume`, the job defaults to the job of the newest round-start checkpoint at this site. `training resume --checkpoint` starts from a given model file, `--start-round` sets the round when the checkpoint's round is unknown, and `--force` submits without asking the FL server whether it still runs the job.
