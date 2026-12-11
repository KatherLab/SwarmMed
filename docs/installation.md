---
icon: material/download
title: Installation
description: Install SwarmMedHub and the swarmed CLI on a Linux host with Docker Compose.
---

# Installation

This page installs SwarmMed on one host. You get the SwarmMedHub web interface with the services it runs on (PostgreSQL, Redis, MinIO, nginx, a Celery worker and the script sandbox) and the `swarmed` CLI, which runs inside the web interface's application container. Every site that runs its own SwarmMedHub repeats these steps. [Networking](networking.md) explains how the sites of a study reach each other, and [Threat model](threat-model.md) what each site has to trust.

## :material-format-list-checks: Requirements { #requirements }

### Operating system

Use **Linux** on every host that runs the FL server or a training client. GPU passthrough and host networking for the client containers need it. [Operating systems](operating-systems.md) lists the prerequisites any distribution has to meet. The commands on this page use `apt`. On RPM-based systems use `dnf` and the corresponding Docker and NVIDIA repositories.

People who only use the web interface can use any operating system with a browser. Running SwarmMed itself under Docker Desktop on macOS has only been tested as a local test network on one computer ([macOS and Windows](operating-systems.md#macos-and-windows)).

!!! tip "Tested with"
    A fresh installation on Ubuntu 24.04 passed every step on this page and a first training run. Debian 13, Fedora 44 and Rocky Linux 9 passed installation and network provisioning ([Operating systems](operating-systems.md)).

### Hardware

For the platform alone, without training:

| | Cores | RAM | Disk | GPU |
|---|---|---|---|---|
| Minimum | 4 | 8 GB | 100 GB | none |
| Recommended | 8 | 16 GB | 500 GB SSD | none |

Both are estimates, not tested configurations. A site that trains also needs what its model needs ([Training compute by use case](hardware.md#training-compute-by-use-case)). The breast-MRI worked example needs an NVIDIA GPU. See [Hardware](hardware.md) for memory and disk figures.

### Software and network access

* **Docker Engine with the Compose plugin** (`docker compose`). The Makefile calls `docker` without `sudo`, so run it as a user who may use Docker (see Docker's [post-installation steps](https://docs.docker.com/engine/install/linux-postinstall/)).
* **`git`, `make`, `curl` and `openssl`.**
* **`python3` 3.8 or later** on the host, for the overlay helper. `make install` fetches uv and Python 3.12 for everything else.
* **At sites that train on a GPU:** the NVIDIA driver and the NVIDIA Container Toolkit ([versions that have been run](operating-systems.md#prerequisites-any-linux-distribution)).
* **Internet access while installing.** `make install` downloads uv, Python 3.12 and the Python packages. `make start` builds images from Docker Hub, PyPI, npm and Docker's package repository. MinIO no longer publishes community images, so the stack builds MinIO `RELEASE.2025-09-07T16-13-09Z` from its pinned source (`infrastructure/minio/`). That build clones the source from `github.com`. Starting a network later also downloads a base image and Python packages, unless a prebuilt runtime image is configured ([Networking](networking.md#listening-ports-by-host-role)).
* **Ports.** The stack publishes the web interface on ports 5085, 443 and 80 on all of the host's addresses. Host firewalls such as UFW do not filter ports that Docker publishes. [Networking](networking.md#listening-ports-by-host-role) lists every port and how to restrict them.

!!! warning "The script sandbox is a privileged container"
    The script sandbox, `sandbox-dind`, runs privileged with its own Docker daemon and can load kernel modules on the host ([Security controls](security-controls.md#script-sandbox)). On a host shared with other users, agree on this with the host's administrators first.

## :material-docker: 1. Install Docker { #1-install-docker }

Install Docker Engine and the Compose plugin by following [Docker's documentation](https://docs.docker.com/engine/install/).

## :material-lan-connect: 2. Set up an overlay network (optional) { #2-set-up-an-overlay-network-optional }

Federated training does not need an overlay network. The training sites only have to reach the coordinating host's FL server port ([Networking](networking.md)). Two features of the web interface use this host's overlay address:

* The network form proposes it as the FL server's address. Without an overlay, enter the address in the form's **FL server address** field, or pass it to the CLI with `--server-ip` ([CLI](cli.md)).
* A Hub recognizes itself among a network's participants by its overlay addresses. On another network, list the host's address in `SWARMMEDHUB_LOCAL_ADDRESSES` ([Networking](networking.md#the-overlay-helper-and-the-hub)). Otherwise the Hub sends no status to the other participants' Hubs and shows them as offline. Setting the site's name in `SWARMMEDHUB_LOCAL_PARTICIPANT` does not replace the address here ([How a Hub knows which site it is](networking.md#how-a-hub-knows-which-site-it-is)).

SwarmMed does not install, configure or join the overlay. You join it manually. We recommend NetBird with a management server that the consortium hosts itself. NetBird Cloud is a quick way to try it. Tailscale is the alternative and was used in the worked example. [Networking](networking.md#options) describes these and other options, how to self-host NetBird's management server and how to limit the sites to the FL server's ports. With SwarmMed, NetBird has so far only been tested with containers on one host ([Validation status](networking.md#validation-status)).

=== "NetBird"

    Install the client ([other platforms](https://docs.netbird.io/get-started/install/linux)):

    ```bash
    curl -fsSL https://pkgs.netbird.io/install.sh | sh
    ```

    Join the consortium's network with the address of its management server and your setup key. For a trial on NetBird Cloud, leave out `--management-url`.

    ```bash
    sudo netbird up --management-url https://netbird.example.org --setup-key <SETUP_KEY>
    ```

    Check the address and the connection:

    ```bash
    netbird status      # NetBird IP: 100.64.0.10/16; Management and Signal: Connected
    netbird status -d   # also every peer this host may reach, with its address
    ```

    On a host that also runs Tailscale, Tailscale's firewall rule can drop NetBird's traffic. See [Hosts that also run Tailscale](networking.md#hosts-that-also-run-tailscale).

=== "Tailscale"

    On Ubuntu:

    ```bash
    curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/$(lsb_release -cs).noarmor.gpg | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null
    curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/$(lsb_release -cs).tailscale-keyring.list | sudo tee /etc/apt/sources.list.d/tailscale.list
    sudo apt update
    sudo apt install tailscale
    ```

    For other platforms, see the [Tailscale documentation](https://tailscale.com/docs/install). Log in, then check that this host has an address:

    ```bash
    sudo tailscale up
    tailscale ip -4
    ```

    If DNS stops working after you join a tailnet:

    ```bash
    tailscale set --accept-dns=false
    sudo systemctl restart tailscaled
    ```

### The overlay helper

`make start` launches a helper on the host, `scripts/overlay_watcher.py`. Every 30 s it runs `netbird status --json` and `tailscale status --json` and writes this host's addresses and states to `tmp/overlay_status.json`, where SwarmMedHub reads them. It logs every change of state to `tmp/overlay_watcher.log`.

`SWARMMEDHUB_OVERLAY` in `.env` selects whose address the Hub uses:

| Value | Address used |
|---|---|
| `auto` (default) | NetBird if it is connected, otherwise Tailscale |
| `netbird` | NetBird |
| `tailscale` | Tailscale |
| `none` | No overlay address |

The helper is not a service. After a reboot, start it again with `make overlay`. The **Network** page marks the status as stale when the helper has not reported for two minutes ([Networking](networking.md#the-overlay-helper-and-the-hub)).

## :material-download: 3. Install SwarmMed { #3-install-swarmmed }

### Clone the repository

```bash
git clone https://github.com/KatherLab/SwarmMed.git
cd SwarmMed
```

### Install the Python environment

```bash
make install
```

`make install` installs [uv](https://docs.astral.sh/uv/) into `~/.local/bin` if it is missing, then Python 3.12, and creates the project environment `.venv` on the host. `make env`, the PgBouncer helper and `make docs-serve` run in it. The web interface, the worker and the `swarmed` CLI run in the application containers, which have their own Python environment.

### Environment variables

SwarmMedHub reads its configuration and secrets from `.env`. Create it from `.env.template`:

```bash
make env
```

`make env` generates random values for `SECRET_KEY`, the PostgreSQL, Redis and MinIO passwords, the MinIO encryption key (`MINIO_KMS_SECRET_KEY`), `FERNET_KEYS` and `BACKUP_ENCRYPTION_KEY`. It sets `DOCKER_HOST_IP` and asks for the other values:

| Variable | What to enter |
|---|---|
| `DJANGO_ALLOWED_HOSTS` | Every name and address users type into their browsers, and the address this host gets as a participant when a network is provisioned. A Hub rejects requests for names that are not listed, including other Hubs' status messages ([Networking](networking.md#traffic-between-hubs)). |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | The same names with scheme and port, for example `https://site-a.example.org:5085`. |
| `PUBLIC_URL` | The object store's address used in download links. |
| `HOST_PROJECT_PATH` | The absolute path of the repository on the host. The containers use it to translate paths for the containers they start. Enter the output of `pwd` in the repository. `make env` does not detect it, and it does not treat the default `/path/to/SwarmCloud` as a placeholder, so an empty answer or an unattended run keeps that path and later runs do not ask again. |
| `SWARMMEDHUB_HOSTNAME` | The name shown for this site on the **Network** page. It is also the participant name this host gets when it adds itself as a training client to a network it creates. If it matches the participant name given at provisioning, the Hub finds its own kit in a startup package by it. |
| `SWARMMEDHUB_OVERLAY` | `auto` (default), `netbird`, `tailscale` or `none` ([see above](#the-overlay-helper)). |
| Others | `DEBUG` (keep `False`), the S3 region, the organization, contact, editorial and privacy details for the imprint, privacy and contact pages, the e-mail server settings and `ALLOWED_EXTENSIONS` (file types accepted for data import). `EMAIL_HOST` is the SMTP server's host name, although the prompt describes it as a port. |

The defaults offered for `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` and `PUBLIC_URL` contain example addresses (`192.0.2.10`, `100.64.0.10`). Replace them with this host's own addresses, including its NetBird or Tailscale address. Enter a name for `SWARMMEDHUB_HOSTNAME`. If you leave it empty, the placeholder `replace-with-your-custom-hostname` is stored, and the Hub uses it as this site's name until you set one. `make env` asks again on its next run.

`DOCKER_HOST_IP` is the address on which MinIO's ports are published. On Linux, `make env` sets it to the gateway address of Docker's default bridge network (usually `172.17.0.1`, which is also the fallback). On macOS and Windows it sets `127.0.0.1`.

How `make env` treats an existing `.env`:

* It keeps the values set in it and asks only for those that are empty or still hold a placeholder. Only values that start with `replace-with-` count as placeholders.
* It writes the file with mode 600, readable and writable only by its owner.
* It reads answers from standard input, so you can pipe them in (`printf 'site-a\n' | make env`). An empty answer takes the default shown in brackets.
* Once the input has ended (Ctrl-D, `< /dev/null`, a CI job, or `ssh host make restart`), it asks nothing more. It generates missing secrets and gives other missing variables the template's default, and names them in its output.
* If a variable still holds a `replace-with-…` placeholder, it stops with exit code 1, names the variable and leaves `.env` unchanged. `make start` then stops too. Run `make env` once in a terminal, or set the value in `.env`, before an unattended `make start`.

!!! warning "Variables that are not in the template"
    Every `make start` runs `make env` again, which rewrites `.env` from `.env.template` and drops any variable that the template does not contain. Put other settings in `docker-compose.override.yml`. This applies, for example, to the port and start-mode variables and `SWARMMEDHUB_LOCAL_ADDRESSES` described in [Networking](networking.md).

### Build and start

```bash
make start
```

`make start` runs `make install`, `make env`, the PgBouncer configuration script, `make generate-certs`, `make overlay`, `docker compose build` and `docker compose up -d`, in that order.

* **CA passphrase.** `make generate-certs` creates the platform's internal certificate authority (CA) and the service certificates for MinIO, PostgreSQL, PgBouncer, Redis and nginx. It asks for a passphrase that protects the CA's private key (`Enter passphrase for the internal CA key:`). For an unattended installation, set it in the environment: `CA_PASSPHRASE='…' make start`. Every later `make start` and `make restart` replaces the CA and all service certificates and asks for a new passphrase ([Security controls](security-controls.md#internal-tls-private-pki)).
* **MinIO.** The first build compiles MinIO from source.
* **Restarts.** Every service has the restart policy `always`, so Docker starts the stack again after a reboot. The overlay helper is not restarted. Run `make overlay`.
* **PgBouncer.** On a new installation the `pgbouncer` container exits right after it starts, and Docker keeps restarting it. The likely cause is that it cannot read its configuration, which is written with mode 0600 for the user who ran `make`. The default configuration does not use PgBouncer (`DB_HOST=postgres`), so the Hub is not affected ([Security controls](security-controls.md#database-proxy-pgbouncer)).

Other commands:

| Command | What it does |
|---|---|
| `make stop` | Stops the stack and removes its containers. Database and object-store volumes are kept. |
| `make restart` | `make stop`, then `make start`. |
| `make logs` | Follows the logs of the application and the worker. |
| `docker compose logs -f` | Follows the logs of every service. |

## :material-account-key-outline: 4. Create a superuser { #4-create-a-superuser }

```bash
make superuser
```

The superuser has full access to all features and settings, like an administrator.

Open the web interface at `https://<host>:5085`, where `<host>` is a name or address listed in `DJANGO_ALLOWED_HOSTS`. Port 443 serves the same site. Plain HTTP on port 80 redirects to port 5085. Expect a certificate warning ([next step](#5-trusting-the-internal-root-ca)).

Check that the CLI reaches the database, with the superuser's name:

```bash
docker exec -w /app swarmmedhub python3 -m swarmed_cli.main project list --user <username>
```

On a SwarmMedHub host, run the CLI inside the application container like this. `uv run swarmed …` on the host also works for some commands, but is less tested ([Running on the host](cli.md#running-on-the-host)).

## :material-certificate-outline: 5. Trust the internal root CA { #5-trusting-the-internal-root-ca }

The installation's internal CA (`.secrets/certs/internal/ca.crt`) issues the web interface's certificate. The certificate covers `localhost`, `127.0.0.1` and the internal names `swarmmedhub`, `host.docker.internal` and `172.17.0.1`. It does not cover the host's own name or address, and SwarmMed has no setting to add them.

* On the host itself, a browser that trusts the internal CA shows no warning for `https://localhost:5085`.
* On other computers, which reach the host by its name or address, the warning remains even with the CA trusted.

To add the CA to the system trust store on Ubuntu or Debian:

```bash
sudo cp .secrets/certs/internal/ca.crt /usr/local/share/ca-certificates/internal-ca.crt
sudo update-ca-certificates
```

Tools such as `curl` use the system trust store. Browsers can keep their own store and then need the CA imported there.

!!! note
    Every `make start` creates a new CA, so repeat this step after each one.

## :material-lifebuoy: Troubleshooting { #troubleshooting }

[Troubleshooting](troubleshooting.md) covers common errors in installation, GPUs, the CLI, networking, training and results. For the overlay, `netbird status -d` shows whether the management and signal servers are reachable and lists every peer with its state. `tmp/overlay_watcher.log` records every change of state the overlay helper saw.

## :material-delete-outline: Deinstallation { #deinstallation }

### 1. Remove the stack and generated files

!!! danger "`make deinstall` deletes data and Docker images without asking"
    Export everything you need to keep first. `make deinstall`:

    * Stops the stack and deletes its containers, networks and volumes (`docker compose down --remove-orphans --rmi local -v`). This deletes the PostgreSQL volume with every user, project, network, training job and the audit log, and the MinIO volume with all imported data, project code and synchronized results.
    * Deletes the application and worker images that the stack built.
    * Runs `docker builder prune -af` and `docker image prune -af`. These delete all build caches and **every image on the host that no container uses**, not only SwarmMed's, for example training runtime images and other deployments' images.
    * Deletes `.venv`, `.cache/uv`, `staticfiles`, `_build`, `tmp` and `workspaces/`. `workspaces/` holds every network's startup kits and private keys and the FL workspaces with their training results.
    * Deletes the generated certificates and keys in `.secrets/certs`, `.secrets/docker` and `.secrets/pgbouncer`.

    It does not delete `.env` (the deployment's passwords and keys), `media/`, `results/`, the rest of the source directory, uv and the Python it installed in your home directory, or the overlay client.

```bash
make deinstall
```

`make deinstall` deletes the directories as your user and ignores errors. Files that the containers created as root or as another user can remain, including private keys in `workspaces/`. Check what is left and remove it with `sudo`.

`make deinstall` first stops the overlay helper (`make overlay-stop`). It does not stop `scripts/tailscale_watcher.sh`, the helper of earlier versions. Stop that with `pkill -f tailscale_watcher.sh`.

### 2. Remove the source directory (optional)

To also remove the code, `.env` and anything else left in the directory, run from its parent directory:

```bash
sudo rm -r SwarmMed
```

Docker creates some files in it as root, for example `infrastructure/certbot/`, hence `sudo`.

### 3. Remove the overlay client (optional)

On Debian and Ubuntu:

```bash
sudo apt remove netbird      # NetBird
sudo apt remove tailscale    # Tailscale
```

NetBird keeps the host's state, including its private key, in `/var/lib/netbird`. Delete that directory too. Then remove the host in the NetBird dashboard or the Tailscale admin console, so that its key no longer belongs to the network.
