---
icon: material/lan
title: Networking
description: What SwarmMed needs from the network, which ports to open at each site, and how to connect the sites with NetBird, Tailscale, WireGuard, OpenVPN, IPsec or plain firewall rules.
---

# Networking

This page is for the IT and network staff who connect the sites of a SwarmMed
study. It explains what traffic SwarmMed sends, which ports each host opens, how
to choose and set up the network layer between the sites, and how to hand out the
startup package safely.

SwarmMed does not require any particular overlay network. Federated training
needs one IPv4 address at the coordinating site that every other site can reach,
and one inbound TCP port there. Any network layer your information security team
already approves can provide that. For a consortium that has no shared network
yet, we recommend [NetBird](https://netbird.io/) with a management server that
the consortium hosts itself.

## :material-graph-outline: Topology { #topology }

* The **coordinating site** runs the NVIDIA FLARE server (the FL server).
* Every **participating site** runs an FL client that connects to the FL server
  and keeps the connection open.
* In a swarm run the server does not aggregate, but every message between the
  sites, model updates included, is relayed through it. The sites never connect
  to each other directly (see
  [Threat model](threat-model.md#3-the-coordinating-host-sees-model-updates-default-configuration)).
* Each site may also run its own SwarmMedHub. The Hubs can exchange status with
  each other over HTTPS. This is optional and training does not depend on it.

## :material-format-list-checks: What the platform requires { #what-the-platform-requires }

| Direction | Endpoint | Default port | Purpose |
|---|---|---|---|
| participating site → coordinating site | FL server, fed-learn port | 8002 | client registration, task exchange, model payloads |
| participating site's Hub, if any → coordinating site | FL server, admin port | 8003 | job-status polling every 60 s. Job submission and the check before `swarmed training resume`, if run from that Hub |
| every Hub ↔ every other participant's Hub | SwarmMedHub HTTPS | 5085 (fixed) | status exchange and training-state mirroring. Optional |
| users' browsers → their own site | SwarmMedHub web interface | 5085 (443 serves the same site) | the web interface |

In short:

* **Only the coordinating site needs inbound connections:** TCP 8002 (fed-learn)
  and, if participating sites run a Hub, TCP 8003 (admin) and optionally 5085.
* **Participating sites in client-only mode need only outbound connections** to
  one host and one or two ports. They need no public IP, but each needs a stable
  IPv4 address of its own (see [Addressing](#addressing)).
* **A standby site** (see [Server failover](server-failover.md)) needs the same
  address and inbound rules as the coordinating site, in case it has to take over
  the server.

The coordinating site's own Hub and the `swarmed` CLI reach the admin port on
the same host, so job submission there needs no firewall opening. A participating
Hub's job monitor polls the admin port every 60 s once the startup bundle is
imported. If the port is blocked, each poll waits for a timeout. The Hub's job
records do not depend on it, because they come from the jobs the Hub submits and
from the logs of its own FL containers.

### Change the FL ports

Set `SWARMMEDHUB_FED_LEARN_PORT` and `SWARMMEDHUB_ADMIN_PORT` if 8002 or 8003 are
already in use on the host, for example by another FLARE deployment. The FL
server container cannot start on a port that is taken. The ports are written into
the startup kits at provisioning, so set both variables before you create the
network, for both the `app` and the `celery_worker` service. Networks provisioned
earlier keep their ports.

`SWARMMEDHUB_FLARE_ADMIN_PORT` only adds a port to the connectivity probe that is
logged before each job submission.

!!! tip "Shared hosts"
    The Hub keeps polling every network that is provisioned, starting or running.
    On a host that runs another FLARE deployment, polls on the default ports reach
    the other server and fail certificate verification, which fills the worker
    log. Stop or delete networks you no longer use.

### Client-only and server-only mode

Every site's startup bundle also contains the FL server's kit. Without
client-only mode, starting the network at a participating site also starts a
local copy of the FL server, which publishes the FL ports on that host, and the
site's client registers with that local server instead of the coordinator.

Set client-only mode, and the site's name as provisioned, in
`docker-compose.override.yml` next to `docker-compose.yml` at each participating
site:

```yaml
# docker-compose.override.yml at a participating site
services:
  app:
    environment:
      - SWARMMEDHUB_LOCAL_PARTICIPANT=site-a   # the site's name as provisioned
  celery_worker:
    environment:
      - SWARMMEDHUB_CLIENT_ONLY_MODE=true
      - SWARMMEDHUB_LOCAL_PARTICIPANT=site-a
```

Apply it with `docker compose up -d app celery_worker`. The Celery worker starts
the network, so the mode must be set there. The `app` container imports the
startup package, so it needs the site's name too.

Without `SWARMMEDHUB_LOCAL_PARTICIPANT`, the start aborts unless the hostname or
one of the host's addresses (its NetBird and Tailscale addresses and those in
`SWARMMEDHUB_LOCAL_ADDRESSES`) matches a site in the bundle.

On a coordinating host that does not train, set
`SWARMMEDHUB_SERVER_ONLY_MODE=true` for the `celery_worker` instead. Otherwise
starting the network there also starts a client for every site. The port
variables go in the same file, under both services. These settings apply to
every network the Hub starts.

### How a Hub knows which site it is

A Hub identifies its own site in one of two ways:

* from `SWARMMEDHUB_LOCAL_PARTICIPANT`, the site's name as provisioned, or
* from its own addresses: its NetBird and Tailscale addresses and those in
  `SWARMMEDHUB_LOCAL_ADDRESSES`. One of them must be the address the site was
  provisioned with.

The two are used for different things:

| The Hub ... | with `SWARMMEDHUB_LOCAL_PARTICIPANT` | with the provisioned address among its own |
|---|---|---|
| starts the site's FL client from the bundle (`swarmed network start`, `swarmed network failover`) | yes, set for `celery_worker` | yes |
| records the jobs its FL client runs, also those started at another Hub, and resumes them (`swarmed training checkpoints`, `swarmed training resume`) | not needed | not needed |
| sends its status to other Hubs and mirrors their training state ([Traffic between Hubs](#traffic-between-hubs)) | no | yes |
| shows its own FL client as online in `swarmed network status` and on the Network page | no | yes |
| at the coordinating host, shows client status from its FL server's log on the Network page | no, the server has no site name | yes |
| warns at import when a single site's kit belongs to another site | yes, set for `app` | no |

Recommended settings:

* Set `SWARMMEDHUB_LOCAL_PARTICIPANT` for both services at every site that
  trains, the standby included.
* At the coordinating host, list the server address in
  `SWARMMEDHUB_LOCAL_ADDRESSES`, unless it is the host's NetBird or Tailscale
  address.
* At a site whose Hub should exchange status with other Hubs, list the site's
  provisioned address in `SWARMMEDHUB_LOCAL_ADDRESSES` in the same way.

Job records and `swarmed training resume` need neither setting and no connection
between Hubs on port 5085. A Hub finds an interrupted job by its folder in the
network's workspace even without a record of it. Up to version 1.0.5 this was
not the case (see [Server failover](server-failover.md#testing-status)).

## :material-ethernet: Listening ports by host role { #listening-ports-by-host-role }

What a default installation listens on. "All addresses" means every IPv4 and
IPv6 address of the host.

**Coordinating host**

| Port (default) | Bound to | Service | Must be reachable from |
|---|---|---|---|
| 8002/tcp, fed-learn | all addresses | FL server container | every participating site's FL client |
| 8003/tcp, admin | all addresses | FL server container | participating sites' Hubs, if they run one |
| 5085/tcp | all addresses | nginx, HTTPS | users' browsers. Other participants' Hubs (optional) |
| 443/tcp | all addresses | nginx, HTTPS, same site as 5085 | nothing in the platform |
| 80/tcp | all addresses | nginx, HTTP | nothing. Redirects to `https://<host>:5085` and serves Let's Encrypt challenges, which are not set up by default |
| 9000, 9001/tcp | `DOCKER_HOST_IP` | MinIO API and console | this host and its containers |
| 5432/tcp | 127.0.0.1 | PostgreSQL | this host |
| 6379/tcp | 127.0.0.1 | Redis, TLS only | this host |

If the coordinating host also trains, it also runs an FL client with the
listener below.

**Participating site**

| Port (default) | Bound to | Service | Must be reachable from |
|---|---|---|---|
| random, 1025–65535/tcp | all IPv4 addresses | FL client's internal listener, unencrypted | this host only (the client's own job processes) |

A participating site that runs its own Hub also has the nginx, MinIO, PostgreSQL
and Redis ports of the coordinating host. The FL client runs with host
networking, so ordinary host firewall rules apply to its listener. Keep it closed
to other hosts.

Notes:

* On Linux, `make env` sets `DOCKER_HOST_IP` to the gateway of Docker's default
  bridge (usually 172.17.0.1, also the fallback). On macOS and Windows it sets
  127.0.0.1. A value already in `.env` is kept. `POSTGRES_BIND_ADDR` and
  `POSTGRES_HOST_PORT` change the PostgreSQL binding.
* Local test networks publish no ports unless
  `SWARMMEDHUB_LOCAL_TEST_PUBLISH_PORTS` is set. `make docs-serve` listens on
  0.0.0.0:9999 while it runs.

!!! warning "Docker bypasses host firewalls"
    Ports published by Docker (nginx and the FL server) are opened in Docker's own
    packet-filter rules and are not filtered by host firewalls such as UFW.
    Restrict them with rules in Docker's `DOCKER-USER` chain on the external
    interface, or at a network firewall. SwarmMed has no setting that binds the FL
    server's ports to a single address.

**Outbound downloads.** A host that starts a network builds the runtime image at
that point, which downloads a base image from Docker Hub and Python packages from
PyPI. To avoid this, put a prebuilt image on the host and set
`SWARMMEDHUB_FLARE_IMAGE` together with `SWARMMEDHUB_FORCE_CONFIGURED_IMAGE=true`
(see [Runtime backend and portability](runtime-backend.md#nvflare-version)).
Installing the Hub also downloads from public registries, and building its images
fetches MinIO's source from `github.com`.

## :material-transit-connection-variant: Traffic between Hubs { #traffic-between-hubs }

When participating sites run their own SwarmMedHub, the Hubs exchange status over
HTTPS on port 5085. This port is fixed in the code. Training does not need any of
this traffic.

* **Status exchange.** Every 30 s, and whenever someone opens the Network page, a
  Hub posts its status to
  `https://<participant address>:5085/network/api/gossip/<network>/` for every
  other participant. The coordinating Hub also forwards every client's status as
  its FL server's log shows it.
* **Training-state mirroring.** While someone has the Training page or the home
  page open, a Hub asks the coordinating Hub, then up to three participants' Hubs,
  for the current job state every few seconds, waiting up to 2 s for each.

Both need **inbound** connections on port 5085 at the receiving Hub:

* Without them, a participating Hub's Network page shows the others as "Offline"
  (never heard from) or "Offline (Stale)" (nothing for three minutes).
* Without them, its Training page falls back to other Hubs, its own client
  container's log and its admin-port polling.
* Each peer that silently drops these connections delays every status refresh by
  up to 2 s.
* Training, model exchange, results, job records and `swarmed training resume`
  are not affected.

A Hub accepts these requests only if the address it was provisioned with is in
its `DJANGO_ALLOWED_HOSTS`. A Hub sends status only if it finds one of its own
addresses among the participants
([How a Hub knows which site it is](#how-a-hub-knows-which-site-it-is)). If it
finds none, it logs this once every six hours.

!!! warning "Peer certificates are not verified by default"
    The channel uses HTTPS without certificate verification
    (`SWARMMEDHUB_SKIP_PEER_SSL_VERIFY=true` by default). To verify, set
    `SWARMMEDHUB_SKIP_PEER_SSL_VERIFY=false` and point `SWARMMEDHUB_CA_CERT` at a
    CA bundle that has issued every peer's certificate. Set both for `app` and
    `celery_worker` in `docker-compose.override.yml`, not in `.env`.

    Verification does not work with the generated certificates. Each site's web
    certificate is issued by that site's own internal CA and names only local
    names and addresses (`localhost`, `swarmmedhub`, `host.docker.internal`,
    `127.0.0.1` and `172.17.0.1`), not the site's address. Requests are
    authenticated with one token per network, which every site's startup bundle
    carries, so anyone holding a bundle can post status for any participant.
    Restrict port 5085 to the participants' addresses.

!!! note "Known limitation"
    The coordinating Hub's Network page may show connected remote clients as
    offline. A defect in that display has been fixed, but the fix has not been
    checked in a multi-site run. Check connectivity in the FL server's log instead
    (see [Troubleshooting](#troubleshooting)).

Training containers that use the platform's data adapter ask their own Hub for
their data manifest over HTTPS on port 5085 of their own host. This needs no
connection to other sites. Jobs submitted by Hubs up to version 1.0.5 asked the
FL server's host first.

## :material-ip-network-outline: Addressing { #addressing }

The FL server's address is fixed when the network is provisioned. It is written
into every startup kit (`startup/server_host.txt`) and becomes a hosts entry for
the name `server` in the client containers. It must be an IPv4 address that every
participant can reach and that stays the same for the whole study.

Any network layer works, as long as every site can reach that address. Give the
address in one of two ways:

* **Web interface.** Enter it in the **FL server address** field of the network
  form. Since version 1.0.3 the form proposes this host's current NetBird or
  Tailscale address, or, with `SWARMMEDHUB_OVERLAY=none`, the first address in
  `SWARMMEDHUB_LOCAL_ADDRESSES`. You can type another address instead. If the
  Hub has no current address to propose, the field is required.
* **CLI.** Pass `--server-ip`, and one `--participant NAME=IPv4` per site. Run the
  CLI inside the Hub's app container (see [CLI](cli.md)):

```bash
docker exec -w /app swarmmedhub python3 -m swarmed_cli.main network create \
  --user alice --project <PROJECT_UUID> --name "Hospital Swarm" \
  --server-ip 10.90.0.1 \
  --participant site-a=10.90.0.12 \
  --participant site-b=10.90.0.13 \
  --no-local-client
```

Rules for the server address:

* It must be a dotted IPv4 address. Host names, IPv6 addresses, addresses with a
  prefix length (`100.64.0.10/16`), and loopback, link-local, multicast, reserved
  and `0.0.0.0/8` addresses are rejected.
* Left empty, the Hub uses this host's current overlay address. The network is
  not created if there is none, for example because the overlay is not connected
  or the overlay helper has not reported for more than two minutes.
* If the server address is not one of this host's NetBird or Tailscale
  addresses, list it in `SWARMMEDHUB_LOCAL_ADDRESSES`. Otherwise the Hub does not
  recognise itself as the server. The CLI and the Network page warn about this.
* The web interface always adds the coordinating host as a training site. The CLI
  does so unless you pass `--no-local-client`.

Each participant's address does not have to be public or reachable from other
sites, but it must stay assigned to that site's host for the study. It is written
into the startup package, other Hubs use it to reach that site's Hub, and the
site's Hub uses it to recognise itself. FLARE itself does not use it. A
participant without a valid IPv4 address gets no startup kit, and provisioning
only logs a warning.

### The overlay helper and the Hub

SwarmMed does not install, configure or join an overlay network. Join it yourself
(`netbird up`, `tailscale up`). The Hub's containers run neither client.

`make start` and `make overlay` start a small helper on the host,
`scripts/overlay_watcher.py`. Every 30 s it runs `netbird status --json` and
`tailscale status --json` and writes this host's address and state to
`tmp/overlay_status.json`, which the `app` and `celery_worker` containers read
through their bind mount of `tmp/`.

* It needs only the host's `python3` (3.8 or later).
* It logs changes and errors to `tmp/overlay_watcher.log` and keeps running after
  an error.
* It runs once per checkout and holds a lock on `tmp/overlay_watcher.pid`. A pid
  file left by a killed helper is not mistaken for a running one.
* It is not a service. After a reboot, start it again with `make overlay`. Stop
  it with `make overlay-stop`.

`SWARMMEDHUB_OVERLAY` in `.env` selects whose address the Hub uses. Recreate the
containers after a change (`docker compose up -d app celery_worker`).

| Value | Address the Hub uses |
|---|---|
| `auto` (default) | NetBird's if NetBird is connected, otherwise Tailscale's if Tailscale is connected. If neither is connected, the Network page shows the installed one's state, and no server address is proposed |
| `netbird` | NetBird's only |
| `tailscale` | Tailscale's only |
| `none` | no overlay. The first address in `SWARMMEDHUB_LOCAL_ADDRESSES`, if any |

The Hub uses that address:

* as the proposed server address of a new network.
* To recognise which participant it is. All addresses the helper reports count,
  and so does every address in `SWARMMEDHUB_LOCAL_ADDRESSES`. With
  `SWARMMEDHUB_OVERLAY=none` only the latter count.
* As one way, with `SWARMMEDHUB_LOCAL_PARTICIPANT` and the hostname, to pick the
  local client kit from a bundle.
* For the overlay status on the Network page: address, state, connected peers and
  the time of the last update. The page warns if the address is missing from
  `DJANGO_ALLOWED_HOSTS`.

**Stale status.** A status older than two minutes
(`SWARMMEDHUB_OVERLAY_STALE_SECONDS`, default 120) is shown as stale. For a helper
started with a longer `--interval`, the limit is three intervals, at most 30
minutes. A status dated more than one minute in the future is stale too. A stale
address still identifies this host, but is not used as the server address of a
new network. FL traffic never uses the helper's data. It uses the provisioned
addresses.

`SWARMMEDHUB_LOCAL_ADDRESSES` lists further IPv4 addresses of this host,
comma-separated, for example a WireGuard or routed address. `make env` drops
variables that are not in `.env.template`, so set it, like
`SWARMMEDHUB_OVERLAY_STALE_SECONDS`, for both `app` and `celery_worker` in
`docker-compose.override.yml`.

??? note "Helper details"
    * The helper reads `netbirdIp` from `netbird status --json`. It does not use
      `netbird status --ipv4`, which prints login instructions and exits 0 when
      NetBird needs a login.
    * From NetBird 0.83, the daemon includes the address in its status only for
      root and the user who connected the client. The helper then reads the
      address of the interface `wt0` with `ip -4 addr`. Set
      `SWARMMEDHUB_NETBIRD_INTERFACE` when starting the helper if NetBird uses
      another interface name.
    * The old helper, `scripts/tailscale_watcher.sh`, wrote
      `tmp/tailscale_status.json`. The Hub still reads that file when the new one
      is missing or stale, and ignores it once the new helper has written a more
      recent status. The script now starts the new helper with
      `--provider tailscale`, so cron entries or systemd units that call it keep
      working. Replace them with `make overlay`. Stop an old running copy with
      `pkill -f tailscale_watcher.sh`.

## :material-package-variant-closed-check: Verifying the startup package { #verifying-the-startup-package }

The coordinating site exports one startup package for the whole network and
hands it to every other site outside SwarmMed. The package contains
`manifest.json`, which lists the SHA-256 of every other file and summarises what
the sites share: the root CA and FL server certificate fingerprints, the server
address, the FL ports, and the participants with their addresses and certificate
fingerprints. The **network fingerprint** is the SHA-256 of `manifest.json`,
shown as 16 groups of four characters so that it can be read aloud. You can also
compute it with `unzip -p <package>.zip manifest.json | sha256sum`.

A Hub checks a package before it writes anything from it. Every listed file must
be present with its SHA-256, no other file may be present, every site's kit must
hold the same manifest, and the summary must match the files. Unsafe entries
(symbolic links, absolute paths, `..` components, unsupported compression) and
oversized packages (over 1 GiB, a file over 256 MiB, or over 100,000 entries) are
refused. If anything differs, the import names the first file that does and writes
nothing. A single site's kit, taken out of the package, shows the same
fingerprint as the whole package.

Hand the package over like this:

1. **Export once.** At the coordinating site, export the package with **Kits** on
   the Network page or with `swarmed network export-package`, and note the network
   fingerprint. The command prints it, and the Network page shows it after a
   reload. Export before the network first starts. After a run, the kits can hold
   logs and job folders, and a later export has another fingerprint.
2. **Send it** over an encrypted channel to a named person at every site.
3. **Import with the fingerprint.** The coordinating site reads the fingerprint
   out by phone or video call, and each site imports with it:

    ```bash
    swarmed network import --user alice --project <PROJECT_UUID> \
      --name "Hospital Swarm" --package <package>.zip \
      --expect-fingerprint '<fingerprint>'
    ```

    In the web interface, fill in **Expected fingerprint**. A package with another
    fingerprint, or without one, is not imported. Alternatively, all sites import
    without it and compare the fingerprint shown after the import in one joint
    call before anyone starts the network. The import also names the kit's site.
    Check that it is yours. If `SWARMMEDHUB_LOCAL_PARTICIPANT` names another site,
    the import warns.
4. **Optionally check the signatures.** Compare the root CA fingerprint shown on
   the Network page and by `swarmed network show` with
   `openssl x509 -noout -fingerprint -sha256 -in <kit>/startup/rootCA.pem`, and
   run NVIDIA FLARE's check of the kit:

    ```bash
    test -f <kit>/startup/signature.json && \
      python -m nvflare.tool.verify_startup_kits -f <kit>/startup -c <kit>/startup/rootCA.pem
    ```

    The check prints nothing on success and exits with status 1 on a mismatch.
    `<kit>` is a kit's folder in
    `workspaces/<project>/<network>/workspace/<study>/prod_00/`, or a site's kit
    unpacked from the package. See [NVIDIA FLARE's signatures](#nvidia-flares-signatures)
    for when it fails.

Compare the fingerprint among all sites, not only each site with the coordinating
site. Never compare it over the channel that carried the package.

**What it protects against:** a package that was altered, substituted (for
example one with another root CA), stale or corrupted on the way.

**What it does not protect against:**

* A dishonest or compromised coordinating site. It holds the root CA key and every
  participant's key.
* A copy of the package. Every site's kit carries every site's private key, the FL
  server's key and an administrator identity, so whoever copies it can act as any
  site or as the server. Send it only over an encrypted channel to a named person
  ([Key custody](threat-model.md#key-custody-what-the-startup-package-contains)).
* Changes after the import. An import with `SWARMMEDHUB_SERVER_HOST` set rewrites
  `server_host.txt`, and `swarmed network failover` records a new server address
  in `prod_00/.active_server.json` ([Server failover](server-failover.md)).
* The code that runs. Container images and job code are not part of the package.

A Hub that imported a single site's kit, or imported with
`SWARMMEDHUB_SERVER_HOST` set to another address, cannot export the package.

### NVIDIA FLARE's signatures

NVIDIA FLARE signs each kit's `startup` and `local` folders with the root CA's key
(`signature.json`). SwarmMed starts FLARE in secure mode, in which a server or
client refuses to start if its files do not match their signatures. SwarmMed adds
its own files to each `startup` folder after FLARE has signed it, then signs the
folder again, so FLARE's verifier passes on the `startup` folders as provisioned.

The verifier fails in these cases:

* kits provisioned by SwarmMed 1.0.4 or earlier.
* The FL server's `local` folder, and the server kit as a whole, because NVIDIA
  FLARE 2.7.1 writes `local/comm_config.json` after signing. Run the check on a
  `startup` folder only.
* A kit whose `server_host.txt` the import rewrote because `SWARMMEDHUB_SERVER_HOST`
  differed from the packaged address. FLARE's start-up check does not cover that
  file, so the kit still starts.

A server switch leaves the `startup` folders unchanged. Signatures alone cannot
show that two sites hold the same package, because a kit from another provisioning
carries its own root CA and passes against it. The network fingerprint tells them
apart.

## :material-tune: Options { #options }

Choose any network layer that gives every site a route to the coordinating
host's IPv4 address:

| Option | Control plane | Good fit when | Hub reads it |
|---|---|---|---|
| [NetBird](#netbird-recommended) | self-hostable, open source | the consortium has no shared network yet | yes |
| [Tailscale](#tailscale) | Tailscale Inc. (Headscale as an untried alternative) | sites already use Tailscale | yes |
| [WireGuard](#self-hosted-wireguard) | none, static peers | a few sites and a network team that prefers simple, auditable configs | no |
| [OpenVPN](#openvpn) | existing concentrator | a hospital already runs one | no |
| [Site-to-site IPsec](#site-to-site-ipsec) | institutions' gateways | institutions already exchange traffic this way | no |
| [Direct firewall rules](#no-overlay-at-all) | none | the coordinating host is reachable on a routed address | no |

With any option the Hub does not read, do this:

1. Give the server address explicitly (form field or `--server-ip`) and each
   participant's address with `--participant NAME=IPv4`.
2. Set `SWARMMEDHUB_OVERLAY=none`.
3. At each site set `SWARMMEDHUB_LOCAL_PARTICIPANT`. At the coordinating host,
   and at sites whose Hub should exchange status, list the provisioned address in
   `SWARMMEDHUB_LOCAL_ADDRESSES`
   ([How a Hub knows which site it is](#how-a-hub-knows-which-site-it-is)).

Federated-learning traffic is protected by mutual TLS with every option. An
overlay or tunnel with per-host keys still adds something: the startup bundle
contains every site's keys and the server's key, so TLS alone does not stop one
consortium member from impersonating another on a network path it controls.
Source-address filtering on the server's ports limits who can connect at all.

### NetBird (recommended)

[NetBird](https://netbird.io/) connects hosts with WireGuard tunnels, directly
where possible and through a relay otherwise. Its management server enrols hosts,
assigns addresses and distributes access policies. The management, signal and
relay servers can all be run by the consortium, so no third party mediates the
connections. NetBird Cloud ([app.netbird.io](https://app.netbird.io/)) is a quick
way to try it. For a study, host the management server yourself.

The client is BSD-3-Clause. The management, signal and relay servers, the
combined `netbirdio/netbird-server` image and the dashboard are AGPL-3.0 since
v0.53.0
([announcement](https://netbird.io/knowledge-hub/netbird-agpl-announcement)).
SwarmMed contains no NetBird code. Its helper only runs the client's command line.

#### Self-hosting the management server

NetBird's
[self-hosting quickstart](https://docs.netbird.io/selfhosted/selfhosted-quickstart)
installs, with one script, a combined server (management, signal, relay, STUN and
an embedded identity provider), the dashboard, and Traefik with Let's Encrypt
certificates. It needs:

* a Linux host with at least 1 CPU and 2 GB of RAM.
* A public domain name that points at it.
* TCP 443 and UDP 3478 reachable from the internet.
* TCP 80 free on the host (Traefik binds it for redirects). It need not be
  reachable, because Traefik obtains its certificate over port 443.

The peers need no inbound port, only outbound access
([ports](https://docs.netbird.io/about-netbird/ports-and-firewalls)). Pin the
image versions for a study with `NETBIRD_SERVER_IMAGE` and `DASHBOARD_IMAGE`. The
script uses `latest` otherwise. The
[advanced guide](https://docs.netbird.io/selfhosted/selfhosted-guide) covers
external identity providers and separate containers.

Back up the server's data directory. It holds the peers, their addresses and the
policies. Established connections keep working while the management server is
down, but a peer whose daemon restarts during the outage has no address until the
server is back.

#### Installing the client and joining

On every host that runs the FL server or trains
([other platforms](https://docs.netbird.io/get-started/install/linux)):

```bash
curl -fsSL https://pkgs.netbird.io/install.sh | sh
sudo netbird up --management-url https://netbird.example.org --setup-key <SETUP_KEY>
netbird status       # NetBird IP, and whether management and signal are connected
netbird status -d    # also every peer this host may reach
```

For NetBird Cloud, leave out `--management-url`. The coordinating host's NetBird
address, without the `/16`, is the FL server address. Use the IPv4 address, not
NetBird's DNS name, because the address becomes a Docker hosts entry.

#### Setup keys and groups

Hosts enrolled with a setup key need no user login, and their login does not
expire. Create the keys in the dashboard (**Setup Keys**) or with the
[API](https://docs.netbird.io/api/resources/setup-keys), and let each key put its
hosts into a group:

* a one-off key for the coordinating host, with the group `fl-server`.
* A reusable key, limited to the number of participating sites, with the group
  `fl-clients`.

Do not make the keys ephemeral. NetBird deletes an ephemeral peer after 10 minutes
offline, and it may get a new address when it rejoins. Hand the keys over an
encrypted channel and revoke them once the hosts have joined.

#### Limiting the sites to the FL ports

A new NetBird account has a `Default` policy that lets every peer reach every
other. Replace it with one policy that lets participating sites open TCP
connections to the coordinating host's FL ports. Create it in the dashboard
(**Access Control**, **Policies**) or with the
[API](https://docs.netbird.io/api/resources/policies), then disable or delete
`Default`:

```json
{
  "name": "fl-clients-to-fl-server",
  "enabled": true,
  "rules": [{
    "name": "fed-learn and admin ports",
    "enabled": true,
    "action": "accept",
    "bidirectional": false,
    "protocol": "tcp",
    "ports": ["8002", "8003"],
    "sources": ["<id of the group fl-clients>"],
    "destinations": ["<id of the group fl-server>"]
  }]
}
```

Use your configured ports if you changed them. NetBird's firewall is stateful, so
replies need no rule. If the sites run a Hub, add a rule for TCP 5085 with
`"bidirectional": true` between the two groups. The participating Hubs then
exchange status with the coordinating Hub, but not with each other. This second
rule has not been tested.

#### Addresses

Each NetBird account assigns peer addresses from one range, by default a random
/16 within 100.64.0.0/10. A peer keeps its address as long as it keeps its state
(`/var/lib/netbird`), is not deleted and is not ephemeral. Changing the range
(**Settings**, **Networks**) gives every peer a new address at once
([network settings](https://docs.netbird.io/manage/settings/networks)). The
addresses are written into the startup kits, so choose the range before the first
network is provisioned and do not change it during a study. Pick a range that no
site uses, and avoid Docker's 172.17.0.0/16 and its default address pools.

#### Hosts that also run Tailscale

On Linux, Tailscale by default drops packets from 100.64.0.0/10 that do not arrive
on its own interface
([Tailscale's documentation](https://tailscale.com/docs/reference/cgnat-interoperability)).
NetBird's default range lies inside it, so on a host that runs both, NetBird's
traffic would be dropped. Use one of these remedies (none has been tested with
SwarmMed):

* give the NetBird account a range outside 100.64.0.0/10 before any network is
  provisioned (see [Addresses](#addresses)).
* Set the node attribute `disable-linux-cgnat-drop-rule` for these hosts in the
  tailnet policy file, and keep reverse-path filtering on.
* Start Tailscale with `--netfilter-mode=nodivert`.
* Do not run both on hosts that run the FL server or train.

Let only one of the two manage the host's DNS resolver
(`tailscale set --accept-dns=false` or `netbird up --disable-dns`).

### Tailscale

WireGuard-based, with a coordination service run by Tailscale Inc. Install it on
every host, join the same tailnet with `sudo tailscale up`, and use the
coordinating host's address (`tailscale ip -4`) as the server address. The client
is open source (BSD-3-Clause). The coordination service is not, and cannot be
self-hosted. The tailnet's access control policy can limit the sites to the FL
ports, as with NetBird.

Tailscale clients can also use [Headscale](https://headscale.net/), a
third-party, self-hosted control server (`tailscale up --login-server <url>`).
This combination has not been tried with SwarmMed.

### Self-hosted WireGuard

No control plane, only a small set of static peers. This is often the easiest
setup for a hospital network team to reason about and audit.

```ini
# /etc/wireguard/wg0.conf at a participating site
[Interface]
PrivateKey = <site private key>
Address    = 10.90.0.12/24

[Peer]                       # the coordinating site
PublicKey  = <coordinator public key>
Endpoint   = coordinator.example.org:51820
AllowedIPs = 10.90.0.1/32    # only the FL server, nothing else
PersistentKeepalive = 25
```

Restricting `AllowedIPs` to the coordinator's address means the tunnel cannot
reach anything else. Only the coordinating site needs a reachable UDP endpoint.
Provision each site with its tunnel address (`site-a=10.90.0.12`) and the server
with `--server-ip 10.90.0.1`. In this layout a participating Hub can exchange
status with the coordinating Hub, but not with other participating Hubs.

### OpenVPN

Where a hospital already operates an OpenVPN concentrator, join it rather than
adding another tunnel. Route the coordinating host's address over the existing
profile. FLARE traffic needs no platform change.

### Site-to-site IPsec

The usual arrangement between institutions that already exchange traffic. The
network teams set up a tunnel between each participating site's gateway and the
coordinating site's gateway. The hosts see ordinary routed addresses and need no
VPN client. This takes the most effort to set up, but is often the easiest to get
approved.

### No overlay at all

If the coordinating host has a routed address that participating sites can
reach, for example within one research network or a public address restricted to
the participants' source ranges by firewall rules, FLARE traffic needs no tunnel.
Allow inbound TCP 8002 (and 8003, and optionally 5085) from the participants'
addresses only.

## :material-ip: Docker address pools and VPN ranges { #docker-address-pools-and-vpn-ranges }

SwarmMed creates a Docker bridge network for each SwarmMed network without naming
a subnet, so Docker takes one from its default address pools. If that range
overlaps your VPN's range, Docker routes VPN traffic into the local bridge and the
site cannot reach the server. Only if Docker reports its pools exhausted or
overlapping does SwarmMed name a subnet itself: a free /24 within 10.240.0.0/14
(10.240.0.0 to 10.243.255.255). Keep that range free of VPN addresses too.

Before the first network starts, set `default-address-pools` in
`/etc/docker/daemon.json` to a range that no site uses, and restart Docker. An
existing bridge keeps its old range, so remove and recreate it. Alternatively,
create the bridge (`swarm_<first 12 characters of the network ID>_net`) yourself
with a free subnet. SwarmMed uses an existing bridge of that name.

## :material-check-circle-outline: What has been tested { #validation-status }

| Option | Status |
|---|---|
| Tailscale | Used for the [worked example](breast-mri-worked-example.md): a coordinating host and three training hosts on one tailnet |
| OpenVPN (the consortium's existing VPN) | Used across three hospitals and a coordinating host ([Deployment across three hospitals](deployment-across-three-hospitals.md)). Hospitals connected outbound only. Docker's address pools had to be moved off the VPN's range |
| Direct routed addresses, no overlay | Used within one institution in two failover rehearsals on two lab machines ([Server failover](server-failover.md#testing-status)) |
| NetBird | Tested in containers on one host: self-hosted server, setup keys, the access policy above and a management-server outage. Not yet used for training across hosts, and no Hub has yet created or started a network over NetBird |
| WireGuard, IPsec, Headscale | Not tried. No platform change is expected for FLARE traffic |

The Hub's reading of NetBird (overlay helper, Network page, proposed server
address) is covered by unit tests.

## :material-lifebuoy: Troubleshooting { #troubleshooting }

**Check reachability.** Once the coordinating site has started the network, run
this from each site before starting the site's client:

```bash
nc -zv <server-address> 8002
```

Before the server runs nothing listens, so a refused connection is expected. To
test the path in advance, run a temporary listener on the coordinating host
(`nc -l 8002` with OpenBSD netcat).

**The Network page shows the overlay status as stale, or no status.** The overlay
helper is not running. Start it with `make overlay` and check
`tmp/overlay_watcher.log`. With NetBird, `netbird status -d` shows whether the
management and signal servers are reachable and the state of each peer. With
Tailscale, use `tailscale status`.

**A client starts but never registers.** Common causes:

* outbound traffic to the fed-learn port is blocked.
* The server address changed after provisioning (see below).
* The site was started without client-only mode. It then also runs a
  `swarm-…-server` container, and its client joined that.

**The server's address changed.** Each kit stores it in `startup/server_host.txt`,
and the client container gets it as a hosts entry for `server`. Set
`SWARMMEDHUB_SERVER_HOST=<new IPv4>` for both `app` and `celery_worker` in
`docker-compose.override.yml`. The worker starts the client, and the `app`
container submits jobs and reports `swarmed network status`. Then recreate both
containers and restart the client in client-only mode:

```bash
docker compose up -d app celery_worker
```

The variable takes precedence over `server_host.txt`. Re-provisioning also works,
but issues new certificates that must go to every site again. After a switch to a
standby server, use `swarmed network failover` instead
([Server failover](server-failover.md)).

**Job submission fails while clients are connected.** Submission uses only the
admin port, which the coordinating Hub reaches on the same host, so this is rarely
a firewall problem. The training log lists the hosts and ports the pre-submission
check tried.

**A site's Hub does not list a job another Hub started.** The job monitor runs
every minute and reads jobs from the log of the site's running FL client
container. Containers that SwarmMed did not start carry no
`swarmmedhub.network_id` label and are not read. The Hub can still resume the job:
`swarmed training checkpoints <JOB_UUID> --network <NETWORK_UUID>` finds it by its
folder in the network's workspace
([Server failover](server-failover.md#resuming-the-run)).

**Check what the server sees.** On the coordinating host:

```bash
docker logs swarm-<first 12 characters of the network ID>-server | grep "New client"
```

The address after `@` is the one the client reports for itself, not the source
address of its connection. The same lines are in the server's `log.txt` under
`workspaces/<project ID>/<network ID>/workspace/<project name>/prod_00/server/`.

**VPN traffic ends up in a Docker network.** See
[Docker address pools and VPN ranges](#docker-address-pools-and-vpn-ranges).
