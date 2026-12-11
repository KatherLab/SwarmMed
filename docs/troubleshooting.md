---
icon: material/lifebuoy
title: Troubleshooting
description: Fixes for common errors when you install and run SwarmMed, from Docker and GPUs to the CLI, networking, training, results and site scripts.
---

# Troubleshooting

This page lists common software errors and their fixes: installation, GPUs, the CLI, networking, training, results, the script sandbox and macOS. It is for operators and researchers who run SwarmMed. Problems outside the software, such as governance, approvals, data harmonization or a model that does not learn, are not covered here.

If no entry helps, open an issue ([Asking for help](#asking-for-help)).

## :material-clipboard-text-search-outline: Collect information first { #collect-information-first }

Run these on the host, from the repository directory:

```bash
git describe --tags            # SwarmMed version
docker version                 # Docker Engine (client and server)
docker compose version         # Compose plugin
docker compose ps              # which services run, and their health
make logs                      # follow the application and Celery worker logs
docker compose logs --tail 200 <service>   # one service, e.g. celery_worker
```

The FL server runs in a container named `swarm-<first 12 characters of the network ID>-server`. Each FL client runs in `swarm-<first 12 characters>-<site name>`. Read their logs with `docker logs <container>`. The FL server's `log.txt` is also in `workspaces/<project ID>/<network ID>/workspace/<project name>/prod_00/server/`.

## :material-download: Installation and start { #installation-and-start }

**`make start` asks for `sudo`, or reports `permission denied` on `/var/run/docker.sock`.**
The Makefile calls `docker` without `sudo`, so the user who runs it must be allowed to use Docker. On Linux, follow Docker's [post-installation steps](https://docs.docker.com/engine/install/linux-postinstall/): add the user to the `docker` group, then log in again. On macOS, see [macOS with Docker Desktop](#macos-with-docker-desktop).

**`docker compose` is not found, or `make start` fails while parsing `docker-compose.yml`.**
SwarmMed needs Docker Engine with the Compose plugin (`docker compose`, version 2 or later). The old stand-alone `docker-compose` (version 1) does not work. SwarmMed is tested with Docker Engine 28.4 to 29.9 on Linux and 29.10 on macOS. Older versions are untested but not known to fail ([Operating systems](operating-systems.md#prerequisites-any-linux-distribution)).

**`make install` fails.**
It downloads `uv`, Python 3.12 and the Python packages, so the host needs internet access during installation. You do not need to create a virtual environment yourself. `make install` creates `.venv` in the repository directory.

**`make start` fails while building MinIO.**
MinIO no longer publishes community images, so the stack builds MinIO from its pinned source, cloned from `github.com` ([Installation](installation.md#software-and-network-access)). Allow access to `github.com` during the build.

**`make env` stops with exit code 1.**
A value in `.env` still holds a placeholder, such as the host name or a host path. The script names the value. Correct it and run `make env` again.

**The browser warns that the certificate is not trusted.**
SwarmMedHub serves HTTPS with a certificate from its own internal certificate authority (CA). Trust that CA on the computers that open the web interface ([Installation](installation.md#5-trusting-the-internal-root-ca)), or configure a public certificate.

**The first network start fails after about 55 minutes.**
The first start builds the training image, which downloads PyTorch and the CUDA libraries. Over a slow connection this can exceed the Celery task limits: `CELERY_TASK_SOFT_TIME_LIMIT` (55 min) and `CELERY_TASK_TIME_LIMIT` (60 min), both in seconds. Raise both for the `celery_worker` service in `docker-compose.override.yml`. Do not set them in `.env`, because `make env`, which every `make start` runs, drops variables that `.env.template` does not contain ([Installation](installation.md#environment-variables)). Recreate the worker with `docker compose up -d celery_worker` and start the network again. Images that are already built are cached.

## :material-expansion-card: GPU { #gpu }

**Training runs on the CPU, or the client container reports that no GPU was found.**
Check each layer in this order:

1. **Driver.** Run `nvidia-smi` on the host. The worked example's runtime uses CUDA 12.1, which needs NVIDIA driver 530.30 or newer.
2. **NVIDIA Container Toolkit.** Run `docker run --rm --gpus all ubuntu nvidia-smi`. If this fails while `nvidia-smi` works on the host, install the toolkit, register it with Docker (`sudo nvidia-ctk runtime configure --runtime=docker`) and restart Docker (`sudo systemctl restart docker`).
3. **SwarmMed.** Stop and start the network (`swarmed network stop`, then `swarmed network start`). SwarmMed checks for a GPU when it starts the client container.

[Operating systems](operating-systems.md#prerequisites-any-linux-distribution) lists the tested drivers and toolkit versions.

## :material-console: CLI { #cli }

**`swarmed: command not found`, or the CLI cannot reach the database.**
Run the CLI on the host, from the repository directory:

```bash
uv run swarmed --help
```

On the host, the CLI uses the database, Redis and object-store ports that the stack publishes, and the internal CA in `.secrets/` ([CLI](cli.md#running-on-the-host)). The stack must be running. If a host command fails, run it in the application container as a Python module:

```bash
docker exec -w /app swarmmedhub python3 -m swarmed_cli.main --help
# optional: a shell function, so that the examples can be typed as shown
swarmed() { docker exec -w /app swarmmedhub python3 -m swarmed_cli.main "$@"; }
```

!!! warning
    Do not run `uv` inside the container. There it replaces the host's `.venv` with an empty environment owned by root.

**The CLI cannot find the acting user, or runs as `root`.**
The CLI takes the user from `--user USERNAME`, then from `SWARMED_USER`, then from the operating-system user: your login name on the host, `root` in the container. Pass the variable into the container like this:

```bash
docker exec -e SWARMED_USER=alice -w /app swarmmedhub python3 -m swarmed_cli.main project list
```

The variable is `SWARMED_USER`, with one M. `SWARMMED_USER` has no effect. The user must exist in SwarmMedHub.

**The CLI reports that no project or network is selected.**
Select them, or pass `--project` or `--network` with each command:

```bash
swarmed project use <PROJECT_UUID>
swarmed network use <NETWORK_UUID>
```

The selection is stored per user in SwarmMedHub's database, so the CLI and the web interface share it.

**A file passed to the CLI is not found.**
In the container, the CLI resolves paths inside the container, whose working directory `/app` is the repository directory. Files for `--code-dir`, `data import`, `--package` and `--out` must lie inside the repository directory on the host, for example `./demo-code` or `tmp/startup.zip`.

**The worker reports that it cannot make a start script executable** after a network was imported with the CLI.
Restart the worker with `docker compose restart celery_worker`. When it starts, it hands `workspaces/` back to `appuser`.

## :material-lan: Networking { #networking }

**A site's client starts but never shows as registered at the FL server.**

1. From the site, test the coordinating server's two ports: `nc -zv <SERVER_ADDRESS> 8002` (training) and `nc -zv <SERVER_ADDRESS> 8003` (administration). Only the coordinating site needs these ports open for inbound connections. Sites in client-only mode connect outbound only.
2. Check that the site started in client-only mode: `SWARMMEDHUB_CLIENT_ONLY_MODE=true` and `SWARMMEDHUB_LOCAL_PARTICIPANT=<site name>` for the `app` and `celery_worker` services. Otherwise the site also runs its own `swarm-…-server` container, and its client joins that server.
3. Check whether the server's address changed after provisioning. Each kit stores it in `startup/server_host.txt`. To override it, set `SWARMMEDHUB_SERVER_HOST=<new IPv4>` ([Networking](networking.md#troubleshooting)).
4. On the coordinating host, look for the client in the server log: `docker logs swarm-<network ID prefix>-server | grep "New client"`.

**Traffic to VPN addresses goes into a Docker network.**
Docker gives each new network an address range from its default pools. If such a range overlaps your VPN's private range, Docker routes VPN traffic into the local Docker network. Move Docker's default address pools (`default-address-pools` in `/etc/docker/daemon.json`) to an unused range. An existing bridge keeps its old range, so replace it as well ([Networking](networking.md)).

**The Network page shows the overlay status as stale.**
The overlay helper is not running. Start it with `make overlay` and read `tmp/overlay_watcher.log`. With NetBird, `netbird status -d` shows the peers. With Tailscale, use `tailscale status`.

**Participants are listed as offline although training runs.**
The status exchange between SwarmMedHub instances is optional. It needs inbound HTTPS on port 5085 at the receiving Hub, so it fails when sites accept no inbound connections. Training is not affected. Check registration in the FL server log instead ([Networking](networking.md)).

## :material-school-outline: Training { #training }

**A site's training process is killed (exit code 137, or `Killed` in the log).**
The process ran out of memory, usually host or container memory rather than GPU memory. Check `dmesg` or the container's exit status. Common causes:

- **Too many data-loader workers.** A data loader that starts one worker per logical CPU can exceed a container's memory limit on a large host. The breast-MRI example caps its workers at 16 since release 1.0.4 ([Deployment across three hospitals](deployment-across-three-hospitals.md)).
- **Batch size and model size.** Reduce the local batch size in the training script, for example with gradient accumulation or mixed precision. All sites must then use the same settings.
- **Container memory limits** set for the installation, for example in `docker-compose.override.yml` or for a privileged container that hosts the installation, that are lower than the model needs.

**The run is aborted after one site stops reporting, or a long local epoch ends the job.**
The FL server ends the job when a site has sent no status report for `max_status_report_interval` (90 s in NVIDIA FLARE 2.7.1), or when no progress has been made for `progress_timeout`. Both are written into the job when it is created, from these variables (in seconds) in the process that submits it:

```bash
SWARMMEDHUB_SWARM_MAX_STATUS_REPORT_INTERVAL=600
SWARMMEDHUB_SWARM_PROGRESS_TIMEOUT=14400
```

Set them under `environment:` for the `app` service in `docker-compose.override.yml`, which submits jobs started in the web interface, then recreate it with `docker compose up -d app`. For a single CLI command, pass them with `docker exec -e …`. Do not put them in `.env`, because the next `make start` drops variables that `.env.template` does not contain. Only jobs created afterwards use the new values. [Server failover settings](server-failover.md#settings) lists all time limits.

**The run shows as running but makes no progress.**
Every site must report in every round, so the other sites wait while one site is down. With long time limits, the job does not end, and the Hub shows a **Stalled** warning. Restart the site's client, then stop the job and resume it from the newest checkpoint ([Server failover](server-failover.md#when-a-site-drops-out)).

**An FL container does not start again after `docker restart`.**
NVIDIA FLARE finds its old process-ID file and refuses to start. Restart networks only through SwarmMed: `swarmed network stop <NETWORK_UUID>`, then `swarmed network start <NETWORK_UUID>`, or the buttons on the Network page.

**A resumed run fails to start over a slow link.**
A resumed job carries the checkpoint. If copying it takes too long, the server times out while deploying the job or starting the workflow (10 s each by default). Raise `SWARMMEDHUB_FLARE_ADMIN_TIMEOUT` and `SWARMMEDHUB_SWARM_START_TASK_TIMEOUT` (since release 1.0.4, see [Server failover](server-failover.md#resuming-over-a-slow-link)).

## :material-chart-box-outline: Results { #results }

**A job has finished in NVIDIA FLARE, but SwarmMedHub still shows it as running.**
The Hub's job monitor reads the job's state once a minute. It runs in the Celery worker, which also runs the scheduler (`celery … worker -B`). Check first that `celery_worker` is running (`docker compose ps`). Then query the job and sync the project's results:

```bash
swarmed training status <JOB_UUID>
swarmed results sync --project <PROJECT_UUID>
```

`results sync` works on a whole project and takes no job identifier.

**No Hub lists a finished cross-site run's results.**
This has been seen once, and its cause is not known ([Deployment across three hospitals](deployment-across-three-hospitals.md)). The final model is still in each site's FL client workspace. A Hub that does not list a job can still find it by its folder in the network's workspace:

```bash
swarmed training checkpoints <JOB_UUID> --network <NETWORK_UUID>
```

## :material-script-text-outline: Site scripts (validation, visualization, explanations) { #site-scripts-validation-visualization-explanations }

**A validation, visualization or results script stops after about five minutes, or is killed.**
These scripts run in the script sandbox, limited to 1 CPU, 1 GB of memory and 300 s per run. Make the script lighter, for example by checking a sample of the files. Explanation scripts have their own limits: `SWARMMEDHUB_EXPLAIN_MEM_LIMIT`, `SWARMMEDHUB_EXPLAIN_CPUS` and `SWARMMEDHUB_EXPLAIN_TIMEOUT` ([Code bundle reference](code-bundle-reference.md#sandbox-environment)).

**A script needs a package that the sandbox does not have.**
An administrator adds it to `Dockerfile.sandbox` and to the `sandbox` extra in `pyproject.toml`, then removes the existing sandbox image. The next script run builds it again. The Makefile has no target for this.

```bash
docker exec sandbox-dind docker rmi swarmmedhub-sandbox
```

**Scripts fail with permission errors when the Celery worker runs as root.**
The sandbox needs the worker to run as the normal user (`appuser`), as in the standard installation. Since release 1.0.6, starting the FL server and clients no longer needs a root worker, also when `HOST_PROJECT_PATH` lies under a folder such as `/root` (see the changelog).

## :material-apple: macOS with Docker Desktop { #macos-with-docker-desktop }

On macOS, SwarmMed has been run only on a single computer with a local test network ([Operating systems](operating-systems.md#macos-and-windows)). Check two settings:

- **File sharing.** If Docker Desktop does not share the folder that holds the repository, bind mounts fail and `make start` falls back to `sudo`. Folders such as `~/Downloads` may not be shared. Add the repository folder under *Settings → Resources → File sharing* and restart Docker Desktop.
- **Memory.** The local test network was run with 12 GB assigned to Docker Desktop (*Settings → Resources → Memory*). Less has not been tried.

Without an NVIDIA GPU, client containers train on the CPU. That is enough for the tabular and other CPU templates, but not for the breast-MRI example.

## :material-help-circle-outline: Asking for help { #asking-for-help }

Open an issue at <https://github.com/KatherLab/SwarmMed/issues>. Include:

- the SwarmMed version (`git describe --tags`), the operating system, `docker version` and `docker compose version`.
- the command or page, and what you expected.
- the relevant log lines (`make logs`, `docker compose logs <service>`, the FL server or client log).

Before you post, remove passwords, keys, startup kits, `.env` contents, host addresses you do not want to publish, and anything derived from patient data. Report security problems privately, as described in `SECURITY.md`.
