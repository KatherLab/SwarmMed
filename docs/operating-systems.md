---
icon: material/monitor
title: Operating systems
description: Which operating systems SwarmMed supports for each role, what a Linux host needs, and what has been tested.
---

# Operating systems

This page lists which operating systems each SwarmMed role runs on, the prerequisites a Linux host has to meet, and what has been tested. Read it before you choose hosts for a study.

In short: users of the web interface can use any operating system with a browser. Hosts that run the FL server or train should run Linux. Multi-host training has been run on Ubuntu 22.04 and 24.04. macOS with Docker Desktop has been run once as a local test network. Windows is untested.

## :material-account-group-outline: By role { #by-role }

| Role | Supported | Untested or limited |
|---|---|---|
| **Training site** (FL client) | Linux, with an NVIDIA GPU or on CPU | macOS with Docker Desktop, CPU only, run once as a local test. Windows (WSL2 or Docker Desktop) untested |
| **Coordinating site** (FL server and platform services) | Linux. No GPU needed | macOS with Docker Desktop, run once as a local test. Windows untested |
| **User of the web interface** | Any operating system with a current browser | |
| **Operator using the `swarmed` CLI** | Linux, inside the application container | On the host (`uv run swarmed …`), see [CLI](cli.md#running-on-the-host) |

A network created in the web interface also makes the coordinating host a training site. The CLI does the same unless you pass `--no-local-client`.

The CLI runs either inside the application container or on the host:

```bash
docker exec -w /app swarmmedhub python3 -m swarmed_cli.main <command>   # in the container
uv run swarmed <command>                                                # on the host
```

On the host, `swarmed_cli/bootstrap.py` replaces the container-internal names in `.env` (`postgres`, `redis`, `minio`) with the ports published on `127.0.0.1` and `DOCKER_HOST_IP`, and uses `.secrets/certs/internal/ca.crt` as the CA. Running inside the container is the tested path ([CLI](cli.md)).

## :material-format-list-checks: Prerequisites (any Linux distribution) { #prerequisites-any-linux-distribution }

Check these rather than the distribution's name. Nothing in the code checks them. Apart from the driver floor, the values are versions that have been run. Older versions are untested, not known to fail.

| Component | Requirement |
|---|---|
| Kernel | A Linux kernel that the installed Docker Engine supports. SwarmMed checks no kernel version |
| Docker Engine | Run on 28.4 to 29.x, with the Compose plugin (`docker compose`) |
| NVIDIA driver | Only at GPU sites. 530.30 or newer for the worked example's CUDA 12.1 runtime (NVIDIA's minimum for CUDA 12.1). Run with 580.x |
| NVIDIA Container Toolkit | Only at GPU sites. Run with 1.13, 1.17 and 1.20 |
| Python 3.12 | On every host with a SwarmMed installation. `make install` fetches uv if it is missing, then Python 3.12 and the project environment |

Any distribution that meets these should work, for example Debian, RHEL and its derivatives (Rocky, AlmaLinux), Fedora or SLES. The [Installation](installation.md) commands use `apt`. On RPM-based systems use `dnf` and the corresponding Docker and NVIDIA repositories. Nothing in the application depends on the package manager.

## :material-check-circle-outline: Tested with { #tested-with }

**Multi-host training** has run on Ubuntu 22.04 and 24.04, with Docker 28.4 to 29.8 and toolkit versions 1.13 to 1.20. The deployment was not sensitive to these versions. See the [Breast MRI worked example](breast-mri-worked-example.md), the [Scalability benchmark](scalability-benchmark.md) and [Deployment across three hospitals](deployment-across-three-hospitals.md).

**Fresh-install tests** followed the README on clean systems: `make install`, `make env`, `make start`, the web interface, `make superuser`, the CLI in the container, project creation, data import and provisioning of a local test network. On Ubuntu they continued with a two-round tabular training run and results sync.

| Distribution | Docker Engine | Result |
|---|---|---|
| Ubuntu 24.04 LTS | 29.1 | Passed end to end, through training and results sync |
| Debian 13 | 29.9 | Passed installation and provisioning |
| Fedora 44 | 29.9 | Passed installation and provisioning |
| Rocky Linux 9 | 29.9 | Passed installation and provisioning |

No distribution-specific defects appeared. On Debian, Fedora and Rocky, the network start ran into the Celery task time limit while several tests downloaded PyTorch and CUDA packages in parallel. The runtime image builds themselves completed.

!!! tip "Slow first network start"
    The first network start builds the runtime image and can take long on a slow connection. Celery ends tasks after `CELERY_TASK_SOFT_TIME_LIMIT` (default 55 min) and `CELERY_TASK_TIME_LIMIT` (default 60 min). These are not in `.env.template`, so set them for the `app` and `celery_worker` services in `docker-compose.override.yml` ([Environment variables](installation.md#environment-variables)).

## :material-docker: Container runtime { #container-runtime }

Everything except GPU access and client networking runs the same on every host. The Django application, the web interface, the CLI, PostgreSQL, MinIO, Redis and nginx run in standard Linux containers.

**GPU passthrough.** Training containers get NVIDIA GPUs through `docker run --gpus all`. SwarmMed detects GPU support in two steps. It checks whether `docker info` lists an `nvidia` runtime. If not, it runs a short `docker run --rm --gpus all` probe against the runtime image. This also detects CDI-only setups and hosts where `--gpus all` works without a runtime entry in `/etc/docker/daemon.json`. Without a GPU, training falls back to the CPU. Override detection with these variables:

| Variable | Effect |
|---|---|
| `SWARMMEDHUB_FORCE_GPU=true` | Use the GPU without detection |
| `SWARMMEDHUB_ENABLE_GPU=false` | Never use the GPU |

**Client networking.** FL client containers use `--network host` on native Linux, except in local test networks. On Docker Desktop (macOS or Windows) SwarmMed switches to Docker bridge networking with `--add-host` entries for `swarmmedhub`, `host.docker.internal` and the FL server. On Linux, set `SWARMMEDHUB_CLIENT_HOST_NETWORK=false` to use bridge mode. Both modes work because client job processes reach their parent at `localhost` and all client-to-server traffic uses outbound gRPC connections. In host mode, the parent's listener accepts connections on all of the host's IPv4 addresses ([Networking](networking.md#listening-ports-by-host-role)).

**Script sandbox.** Site validation, visualization and explanation scripts run in a Docker-in-Docker sandbox. It needs a privileged container on a Linux kernel, which Docker Engine on Linux and Docker Desktop (in its Linux VM) both provide. Scripts are limited to 1 GB of memory, one CPU and 300 s. Explanation scripts default to 2 GB, two CPUs and 900 s. The sandbox cannot reach the Docker socket proxy, PostgreSQL or Redis. It can reach MinIO, the internet and the `app` and `celery_worker` containers ([Security controls](security-controls.md#script-sandbox)).

## :material-monitor: macOS and Windows { #macos-and-windows }

* **Using the web interface: supported.** Nothing is installed on the user's computer, so users can connect from any browser on macOS, Windows or Linux.
* **Running SwarmMed on macOS: one local test, not supported.** The code has paths for Docker Desktop on macOS and Windows (WSL2). A complete local test network ran on one Mac with Apple Silicon and Docker Desktop: the FL server and two training sites as containers on one computer, driven through the web interface. Project creation, data import, data checks, network start, CPU training, results and explanations completed.
* **Untested:** a coordinating site or training site on macOS that serves other hosts, and Windows in any role.
* **No GPU on macOS.** Macs have no NVIDIA GPU, so training runs on the CPU only. That suits tabular and other small models, but not GPU-bound 3D imaging such as the breast-MRI example. On Windows with WSL2 and the NVIDIA Container Toolkit, the GPU probe should detect an NVIDIA GPU, but this is untested.
* **CLI on macOS.** Read-only commands have been run on the host ([CLI](cli.md#running-on-the-host)).

Docker Desktop needs the repository folder shared under **Settings → Resources → File sharing** and enough memory ([Troubleshooting](troubleshooting.md#macos-with-docker-desktop)).

On Docker Desktop, SwarmMed detects the platform from the host OS (`darwin`, `nt`) or the Docker daemon (`Docker Desktop`, a `linuxkit` kernel). The internal certificates and the PostgreSQL TLS key are handled so that bind mounts on macOS and Windows start without ownership errors.
