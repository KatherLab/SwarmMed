---
icon: material/shield-alert-outline
title: Threat model
description: What leaves a site during a SwarmMed study, which adversaries SwarmMed defends against, and what remains exposed.
---

# Threat model

This page describes what leaves a participating institution during a SwarmMed
study, how it is protected, which adversaries the design does and does not defend
against, and what remains exposed. Read it before you agree to join or coordinate a
study, and use it to answer information-security reviews. The controls inside a
single installation are described in [Security controls](security-controls.md).

Decentralized learning reduces data movement. It does not make a collaboration
private by construction.

!!! warning "Pre-release software"
    SwarmMed has not had an external security audit or penetration test. This page
    describes the implemented design, checked against the source code and a running
    deployment. It is not an assurance of security.

## :material-format-list-bulleted: Assumptions { #assumptions }

SwarmMed is designed for a consortium of institutions that have a legal agreement,
have vetted one another, and treat each other as **honest-but-curious**: each
participant runs the protocol correctly but may inspect everything it legitimately
receives. Because every site's admin identity can run code at every other site
([section 4](#4-adversaries-considered)), each institution must also trust every
other participant, and the security of their hosts, with access to its own data.
SwarmMed is not designed for open participation by untrusted parties.

## :material-export: 1. What leaves a site { #1-what-leaves-a-site }

During training, a site exchanges three kinds of traffic with the FL server. Its
web interface exchanges a fourth with the other participants' web interfaces.

| Category | Content | Size |
|---|---|---|
| **Model parameters** | The full model weights after local training, and the aggregated weights received back. No gradients are sent in the default configuration. Local training runs to completion and the resulting weights are exchanged. | One copy of the model per direction per round, two in rounds where the site aggregates. About 94 MB per copy in the [breast MRI worked example](breast-mri-worked-example.md). |
| **Optimization metadata** | Round number, the local training-step count sent with each update (`NUM_STEPS_CURRENT_ROUND`, used as the aggregation weight), task and job identifiers, site name and workflow status reports. | Small, sent in the same messages as the parameters. |
| **Orchestration messages** | Task assignment and acknowledgement, heartbeats, client registration, run lifecycle events and admin commands. Each site's web interface also opens an admin session to the FL server every 60 s to list jobs. | Small. See the [scalability benchmark](scalability-benchmark.md) for measurements. |
| **Hub-to-hub status** | Participant status and training progress, sent directly between the participants' web interfaces over HTTPS on port 5085 ([below](#the-hub-to-hub-status-channel)). | Small JSON messages, every 30 s to each peer. |

**Raw data never leaves a site** in any message that the FLARE workflow or the
hub-to-hub channel sends. This covers images and their DICOM headers, signal
recordings, table rows, free text, patient identifiers, labels and local file paths.

**Validation outputs stay local.** The SwarmMed job does not set
`train_with_evaluation`, so validation metrics are not attached to model updates.
Validation, visualization and explainability scripts run in the site's own script
sandbox, and their results are stored in the site's own database and object store.

!!! warning "The training code runs at every site"
    The job code runs at every site with access to that site's data and network,
    so it can still move raw data off a site. Every site must review the training
    code before it takes part ([section 4](#4-adversaries-considered)).

### Where training data is read

Data loading, preprocessing and training run inside the site's own client
container. The container gets its data in one of two ways. Neither sends raw data
off-site.

* **Local directory.** The directory named by `DATA_DIR` is mounted read-only into
  the client container. Set it in the environment of the process that starts the
  site's client. The platform does not copy, upload or index it.
* **The site's object store.** Files imported in the web interface or with
  `swarmed data import` are stored in the site's own MinIO. A training script that
  uses the platform's data adapter (`flare.get_data_filesystem`, as in every
  training script under `examples/`) fetches a manifest of presigned URLs from the
  site's own web interface and streams each file from MinIO into the container.
  The request carries the project identifier and the project's manifest secret,
  not data. The adapter reaches the web interface on port 5085 of the host's
  loopback address when the client container uses the host's network, and through
  the Docker host gateway otherwise. Plain HTTP is tried only in the second case.

!!! note "Versions 1.0.5 and earlier"
    The data adapter ships with the job, so the behavior above applies to jobs
    submitted by a Hub of version 1.0.6 or later. Earlier versions asked the FL
    server's host first (`https://<server-host>:5085`). That request failed at
    certificate verification unless two installations shared an internal CA.

!!! warning "Fallback addresses and logged URLs"
    When a presigned URL fails, the data adapter (`apps/training/flare_adapter.py`)
    retries the same object path on a fixed list of local names and addresses:
    `minio`, `host.docker.internal`, `localhost`, `127.0.0.1`, the configured
    `DOCKER_HOST_IP` and the container's own address. None of these requests
    verifies certificates, and the retries also try plain HTTP. The object path
    contains each file's uploaded relative path, which can include exam or patient
    identifiers.

    Versions before 9 October 2026 tried a fixed overlay address, `100.127.11.1`,
    first. On an overlay network in the 100.64.0.0/10 range, that address can
    belong to another peer. Update such installations.

    The data adapter also prints every presigned URL it tries, signature included,
    to the job's log at the site. The URLs stay valid for 24 hours. For that time,
    anyone who has a site's job logs and can reach its MinIO can read the files
    they name.

### The hub-to-hub status channel

Separately from FLARE, each site's web interface talks directly to the other
participants' web interfaces over HTTPS on port 5085, at the addresses recorded for
the network.

| Endpoint | What it does |
|---|---|
| `/network/api/gossip/<network>/` | **Status gossip.** Every 30 s, for each running network, the site's worker sends its participant ID and status (for example `Online`) to every other participant. The site that runs the FL server also reports the status it sees for every other participant. |
| `/training/api/state/<network>/` | **Training-state mirroring.** When a browser polls the training status, the web interface asks the FL server's site and up to three other participants for their latest job state: job identifiers, status, rounds, progress, when a round last finished, and the stall warning, which can name a site that dropped out. |
| `/training/api/results/<network>/` | **Model download.** Serves the global model of the network's most recent completed job. SwarmMed never calls it automatically, but any token holder can. |

**Authentication** is one shared token per network, sent in the `X-Gossip-Token`
header with a participant ID that the receiver accepts as given. The gossip
endpoint only logs a mismatch between the sender's address and the address
recorded for that participant. The other two endpoints do not check it. The token
is generated at provisioning and written into the startup package, so every site
holds it. It is also passed into every FLARE container as `GOSSIP_TOKEN`. None of
the three endpoints requires a login when the token is present.

**Certificates are not verified by default.** `SWARMMEDHUB_SKIP_PEER_SSL_VERIFY`
defaults to `true`. Each installation's web certificate is issued by its own
internal CA and names only local names and addresses (`localhost`, `swarmmedhub`,
`host.docker.internal`, `127.0.0.1` and `172.17.0.1`). To turn verification on, you
also need certificates that name each site's address and a CA bundle with every
site's internal CA (`SWARMMEDHUB_CA_CERT`). With verification off, an attacker on
the network path can capture the token and use it as described above.

Training does not depend on this channel. Failures are ignored silently, so a
training run can complete while the web interfaces show remote participants as
offline.

## :material-certificate-outline: 2. Transport and identity { #2-transport-and-identity }

* **Mutual TLS between every participant and the FL server.** FLARE traffic uses
  gRPC over TLS. At provisioning, NVIDIA FLARE issues an X.509 certificate to every
  participant (server, each client, each admin identity) from a root CA generated
  for that study. Every client-to-server and admin-to-server connection presents a
  certificate and verifies the peer's, so a host without a startup kit cannot join.
  [Key custody](#key-custody-what-the-startup-package-contains) describes who holds
  which kit.
* **TLS 1.2 and 1.3.** FLARE connections do not pin protocol versions or ciphers.
  They are negotiated by the BoringSSL library bundled with gRPC, whose defaults
  allow TLS 1.2 and 1.3. The web interface's nginx pins TLS 1.2 and 1.3 with
  `ssl_ciphers HIGH:!aNULL:!MD5`. Check the hosts before you quote a specific cipher
  suite in a security questionnaire.
* **Plain TCP inside each participant.** NVIDIA FLARE's parent and job processes at
  each participant talk over an internal connection without TLS
  (`"connection_security": "clear"`). The job processes connect to the parent at
  `localhost`. The parent's listener uses a random port between 1025 and 65535 and
  accepts connections on all IPv4 addresses, because NVIDIA FLARE 2.7.1 always
  listens on all interfaces. FL clients use host networking by default on Linux, so
  this is every IPv4 address of the host. Close the port to other hosts with a host
  firewall ([Networking](networking.md#listening-ports-by-host-role)).
* **Separate internal PKI.** PostgreSQL, PgBouncer, Redis and MinIO use TLS with
  certificates from a second CA that each installation creates for itself
  ([Security controls](security-controls.md#internal-tls-private-pki)). This PKI is
  unrelated to the study PKI.
* **No certificate verification between web interfaces** by default
  ([section 1](#the-hub-to-hub-status-channel)).
* **Transport confidentiality only.** TLS protects each hop. It does not keep an
  intermediary from reading a payload it relays ([section 3](#3-the-coordinating-host-sees-model-updates-default-configuration)).

### Key custody: what the startup package contains

Provisioning runs on the host where the network is created, usually the host that
also runs the FL server. It generates the study's root CA and every participant's
key pair and keeps all of them. The network's workspace
(`workspaces/<project>/<network>/workspace/<study>/`) holds `state/cert.json` with
the root CA's private key and every participant's private key, plus a kit for every
participant.

The startup package that you export in the web interface or with
`swarmed network export-package` always covers the whole study. It holds one kit per
client site (`node-A.zip`, `node-B.zip`, …), and each kit contains:

| Path in a site's kit | Contents |
|---|---|
| `startup/` | The site's client certificate and private key (`client.crt`, `client.key`), the root CA certificate, the client configuration, start scripts and the FL server's address (`server_host.txt`). Kits provisioned by version 1.0.0 or earlier also hold a second key pair in the site's name. |
| `local/` | The site's NVIDIA FLARE defaults for authorization, resources, privacy and logging. No keys. |
| `admin_startup/` | The site's admin identity, `admin-<site>@nvidia.com`, with NVIDIA FLARE's `project_admin` role, and its private key. |
| `server_startup/` | The FL server's certificate and private key, identical in every kit. |
| `server_local/` | The FL server's local settings, no keys, so that a site can start the server as a standby ([Server failover](server-failover.md)). Missing in kits exported by version 1.0.2 or earlier. |
| `.gossip_token` | The network token for the hub-to-hub channel. |
| `.participants.json` | Every participant's name, organization and IP address. |
| `manifest.json` | The SHA-256 of every other file in the package. Its own SHA-256 is the network fingerprint ([Verifying the startup package](networking.md#verifying-the-startup-package)). |

The package also contains the root CA certificate (not its private key), the
provisioning definition `project.yml`, which gives the path of the network's folder
on the coordinating host, and `runtime_requirements.txt`. Packages exported by
version 1.0.4 or earlier lack `manifest.json`, `project.yml` and
`runtime_requirements.txt`.

Every site imports the whole package, and the import unpacks every kit. **Each site
therefore holds every client's private key, every admin identity, including the
shared admin identity the Hubs use to log in, and the FL server's private key.** To
avoid starting other sites' clients from these copies, run each site in client-only
mode (`SWARMMEDHUB_CLIENT_ONLY_MODE=true` with `SWARMMEDHUB_LOCAL_PARTICIPANT`). The
import also accepts a single site's kit taken out of the package. That leaves out
the other sites' client and admin keys, but not the FL server's key or the
`project_admin` identity. This path is untested.

At every Hub that holds the network, the private keys have mode 644, and the
network's folders and `workspaces/` have mode 755. Their protection therefore
depends on the permissions of the SwarmMed folder and the folders above it. The web
application and worker run as `appuser` (user ID 1000) and take ownership of
`workspaces/`, `media/` and `tmp/` at every start. On many Linux hosts, user ID 1000
is the account of the person who installed SwarmMed.

Consequences:

* Any participant can present any other participant's identity, or the FL
  server's. A certificate shows that its holder is in the study, not which site it
  is.
* Any participant can submit jobs whose code runs at every site
  ([section 4](#4-adversaries-considered)).
* The FL server's log cannot show which Hub acted. Every Hub that holds the whole
  package logs in with the admin identity of the first site in alphabetical order.
  Only the connection's source address tells the Hubs apart.
* `SWARMMEDHUB_PRIVATE_P2P` cannot hide model updates from anyone who holds the
  receiving client's key ([section 3](#3-the-coordinating-host-sees-model-updates-default-configuration)).
* There is no revocation. A leaked kit or package stays valid until the
  certificates expire, 360 days after provisioning (NVIDIA FLARE's default).
* Any project member at a site that holds the network can export the whole package
  again. Exports from the web interface are written to the audit log with the
  network fingerprint and SHA-256. Exports with `swarmed network export-package`
  are not.

Until SwarmMed can export per-site kits, handle the package as follows:

1. Treat the package as the study's master credential. Send it only over an
   encrypted, authenticated channel to a named person at each site. Delete every
   copy outside the web interface's workspace after import.
2. Before the first start, have every site check the network fingerprint, at import
   with `--expect-fingerprint` or by comparing it among all sites
   ([Verifying the startup package](networking.md#verifying-the-startup-package)).
   A matching fingerprint shows that the sites received the same unaltered package.
   It does not show that nobody else copied it, and it does not protect against a
   dishonest or compromised coordinating site.
3. Restrict access to `workspaces/` on every host that holds the network. Limit
   project membership to people who may hold the study's keys. On a shared host,
   put the SwarmMed folder where only the Hub's operators can enter it, and check
   who has user ID 1000 (`getent passwd 1000`).
4. Record in the consortium agreement that every participant holds every identity,
   including the FL server's, and that each site's admin identity can run code at
   every site.
5. If a kit or the package may have leaked, or a site leaves, stop the network and
   provision a new one. Do the same before the certificates expire if the study
   runs longer than 360 days.
6. When the study ends, delete the network in the web interface on every host. This
   removes its workspace and keys, and also the audit-log entries linked to the
   network, so export what you must keep first. Restart the worker before you
   delete, so it can remove files that FL containers wrote as root:

    ```bash
    docker compose restart celery_worker
    ```

    Then delete the network and check that `workspaces/<project>/<network>` is gone.

## :material-eye-outline: 3. The coordinating host sees model updates (default configuration) { #3-the-coordinating-host-sees-model-updates-default-configuration }

This is the most important limitation on this page.

NVIDIA FLARE's swarm workflow is client-controlled. Training and aggregation run on
the clients, and the aggregating client is drawn at random from all participants
each round. However, clients connect only to the server, not to one another
(`"allow_adhoc_conns": false` in every kit). **All client-to-client messages,
including model updates, are relayed through the FL server.** NVIDIA FLARE can
encrypt such a message end to end with the recipient's certificate, but only when
the task is marked secure. That requires both the `private_p2p` option and NVIDIA
FLARE's secure mode.

**SwarmMed turns `private_p2p` off by default.** It passes `private_p2p=False`
unless `SWARMMEDHUB_PRIVATE_P2P` is set to `1`, `true`, `yes` or `on` in the
environment of the process that submits the job. Model updates then pass through
the coordinating host protected only by per-hop TLS, which the relay terminates.
**The institution that runs the FL server can read every model update.** The FL
server's network counters in the [worked example](breast-mri-worked-example.md)
match the volume expected from relaying every transfer.

What this means for a consortium:

* The coordinating institution is inside the trust boundary for model parameters.
  Choose it accordingly and record the choice in the consortium agreement.
* Setting `SWARMMEDHUB_PRIVATE_P2P=true` marks the learn, result and final-model
  tasks secure. SwarmMed's start scripts already enable secure mode
  (`secure_train=true`). With stock NVIDIA FLARE 2.7.1, the whole payload is then
  encrypted to the receiving client's certificate. The MediSwarm build in the
  runtime image used for the worked example (`nvflare_mediswarm`
  2.7.2.dev260427) moves model arrays into a separate download that is not
  encrypted end to end, so the relay can still read the weights. Whether this
  option protects model parameters depends on the NVIDIA FLARE build in
  `SWARMMEDHUB_FLARE_IMAGE`. It has not been validated in a multi-site deployment.
* Even where that encryption works, the keys are widely distributed
  ([Key custody](#key-custody-what-the-startup-package-contains)). It does not hide
  updates from an FL server operator that also holds the clients' keys, which is
  the case when that institution provisioned the study or imported the whole
  package.
* "Peer-to-peer" in this documentation refers to where computation and
  aggregation happen, not to the network path the bytes take.

## :material-incognito: 4. Adversaries considered { #4-adversaries-considered }

| Adversary | Assumed capability | Status |
|---|---|---|
| **Network attacker** between sites | Observes or tampers with traffic on the wire | **Mitigated for FLARE traffic** by mutual TLS with a study-specific CA, and joining requires a startup kit. **Not mitigated for hub-to-hub traffic**, which skips certificate verification by default. Its token also allows downloading the latest global model from any participant ([section 1](#the-hub-to-hub-status-channel)). NVIDIA FLARE's internal connection at each site is plain TCP on a listener open on all of the host's IPv4 addresses ([section 2](#2-transport-and-identity)). |
| **Honest-but-curious participant** | Runs the protocol correctly and inspects everything it legitimately receives | **Partially mitigated.** Every participant receives aggregated weights each round, and the aggregating client receives other sites' updates. Sharing parameters alone does not prevent model inversion, membership inference or gradient leakage. No differential privacy or secure aggregation is configured by default. Every participant also holds every other participant's keys ([section 2](#key-custody-what-the-startup-package-contains)). |
| **Honest-but-curious coordinator** | Operates the FL server | **Not mitigated.** Sees relayed model updates ([section 3](#3-the-coordinating-host-sees-model-updates-default-configuration)), and holds every participant's private key if it provisioned the study or imported the whole package. |
| **Malicious participant** | Sends crafted or poisoned updates, or misuses the keys and rights it was given | **Not mitigated.** There is no robust aggregation, update-norm clipping or anomaly detection, so a participant can degrade or backdoor the joint model. Every site's admin identity has NVIDIA FLARE's `project_admin` role, which may submit jobs with custom code (`byoc`) to all sites. A malicious participant can therefore run arbitrary code in every other site's client container, read that site's data and send it off-site. In a standard installation that code also reaches the Hub's secrets, every other study on that Hub and the unauthenticated Docker API proxy ([What job code can reach at a site](#what-job-code-can-reach-at-a-site)). SwarmMed has no setting to provision a narrower role. Admission control is social and cryptographic (who receives the package), not behavioral. |
| **Compromised site host** | Root on a participating machine | **Not contained.** The host holds its own patient data, which the site must protect. It also holds the whole startup package, so the attacker obtains every participant's identity, the FL server's key and the right to run code at every other site. |
| **Platform user without rights** | Authenticated user of the web interface | **Mitigated** by project membership checks (also for actions on a network named by its identifier), role checks for user management and the log viewer, optional TOTP two-factor authentication, a login lockout per username and client IP address, and an HMAC-chained audit log ([section 6](#6-data-at-rest-and-auditability)). |

### What job code can reach at a site

Job code runs in the FL containers that the site's Hub starts: the client
containers and, at the coordinating or standby site, the server container. In a
standard installation, where the Hub runs in Docker Compose, SwarmMed starts these
containers as root and with every volume of the Hub's application container
(`--volumes-from`). Each FL container therefore sees:

* the whole installation directory, including `.env` (database, Redis and MinIO
  passwords, `SECRET_KEY`, `FERNET_KEYS`, `BACKUP_ENCRYPTION_KEY` and
  `MINIO_KMS_SECRET_KEY`) and `.secrets/` (the services' private keys and the
  script sandbox's Docker CA and client keys).
* `workspaces/`: the startup kits and private keys of every network of every
  project on that Hub, and their training results.

SwarmMed's data adapter and the training scripts of four bundled examples also
load `.env` into the training process's environment.

With this, job code can read every object in the Hub's MinIO, which holds every
project's imported data and results, and act as any participant or admin of any
other study on the Hub. A client container uses the host's network by default, so
it can also reach PostgreSQL and Redis on the host's loopback address, and the
Hub's Docker networks. That includes the unauthenticated Docker API proxy
(`docker-proxy`, port 2375), which controls the host
([Security controls](security-controls.md#host-docker-access)). A test confirmed
that a container on the host network receives the Docker Engine's version from
the proxy without authentication
([Server failover](server-failover.md#testing-status)). That such code can also
create containers and so control the host follows from the proxy's settings. It
was not tried.

A Hub that runs outside containers mounts only the participant's own kit folder,
the internal CA certificate, `DATA_DIR` and `SCRATCH_DIR`. Its containers still run
as root and still reach the Docker API proxy if the same host also runs a Hub in
Docker Compose.

Until this is narrowed:

* Run studies of different consortia on separate Hubs. Give access to a Hub only
  for studies whose consortia may see one another's keys and data.
* Keep nothing in `.env` that the platform does not need.
* Treat the right to submit jobs to a network as the right to administer every
  site's Hub host.
* Do not install a Hub on a host shared with services or containers that the
  study's participants must not control.

## :material-close-circle-outline: 5. What is not implemented { #5-what-is-not-implemented }

State these plainly when you answer an information-security review:

* **No differential privacy.** NVIDIA FLARE ships DP filters. SwarmMed does not
  configure or test them, and there is no privacy budget to report.
* **No homomorphic encryption or secure aggregation.** Available in the NVIDIA
  FLARE ecosystem, not wired up in SwarmMed. Differential privacy or secure
  aggregation can be added where the residual risks are not acceptable, at a cost
  in model accuracy and in complexity.
* **No robustness to malicious updates** (no trimmed mean, median or Krum).
* **No defense against model inversion or membership inference** beyond not
  sharing raw data.
* **No per-site startup kits, certificate revocation or choice of admin role.**
  The package always contains every participant's identity, a leaked certificate
  cannot be revoked, and every admin identity is `project_admin`.
* **No isolation of FL containers from the Hub** in a standard installation
  ([section 4](#what-job-code-can-reach-at-a-site)).
* **No verification tool for the audit-log chain** ([section 6](#6-data-at-rest-and-auditability)).
* **No formal verification or third-party audit.**

## :material-database-lock-outline: 6. Data at rest and auditability { #6-data-at-rest-and-auditability }

* **Object store.** Imported datasets, project code, plots and result artifacts are
  stored in MinIO with SSE-S3 (AES-256). The key (`MINIO_KMS_SECRET_KEY`) is in the
  deployment's `.env` on the same host. Result artifacts and renamed copies written
  before 9 October 2026 are unencrypted until they are written again. Details are
  in [Security controls](security-controls.md#encryption-at-rest).
* **Database and backups.** Selected database fields are encrypted with Fernet.
  Backups are encrypted, and archives are checked for path traversal and symbolic
  links before extraction.
* **Local training data.** Data read from `DATA_DIR` is not managed by the
  platform. Encrypting that disk is the site's responsibility. Put it and the
  platform's volumes on encrypted storage.

**What the audit log records:**

* logins, logouts and failed logins
* data-modifying web requests (POST, PUT, PATCH and DELETE), except login paths and
  requests answered with 404
* downloads of data files, results and startup packages in the web interface
* operational messages from the platform's services, including work started from
  the CLI
* an automatic entry for every creation or update of a platform record (project,
  network, training job, result), except saves that only record training progress

**What it does not record:** page views, CLI commands as such (only through the
messages and automatic entries above), deletions and project membership changes.
The hooks meant to record the last two are never connected.

**How far it can be trusted.** Each entry carries an HMAC-SHA256 signature over its
id, timestamp, user, category, message and the previous entry's signature. You can
detect changes to those fields by recomputing the chain with the database signing
key and `SECRET_KEY`, but SwarmMed ships no verification tool. The log is not
append-only:

* The scheduled retention purge removes project-category entries, which include
  logins and downloads, after 365 days, and data, training, results and network
  entries after 2190 days.
* Entries are deleted with their project or network, and Django-admin superusers
  can delete them.
* IP addresses are blanked after 90 days. The address is not signed.
* When an account is deleted, its entries lose their signed user link and no longer
  verify.
* `make deinstall` deletes the database volume and the whole log.

## :material-shield-check-outline: 7. Recommended deployment posture { #7-recommended-deployment-posture }

1. Run the FL server at the institution the consortium trusts with model
   parameters, and record that decision. If it also provisions the study, it holds
   every participant's keys as well.
2. Restrict the network path between sites ([Networking](networking.md)). FLARE
   training needs inbound access only to the coordinating server's two ports.
   SwarmMed publishes them on all of that host's interfaces, as it does the web
   ports 80, 443 and 5085. The web interfaces also connect to every participant's
   port 5085. Blocking that does not stop training but shows remote participants as
   offline. Firewall NVIDIA FLARE's internal client listener on every participating
   host ([section 2](#2-transport-and-identity)).
3. Use the study PKI for one study only. Re-provision for a new study instead of
   reusing certificates. Handle the startup package as described in
   [Key custody](#key-custody-what-the-startup-package-contains).
4. Give each person their own account, enable two-factor authentication, and
   review the audit log after each training campaign.
5. Treat the joint model as potentially carrying information about every site's
   data when you decide who may download it. Any holder of the network token can
   download it from any participant's web interface.
6. Admit only participants that every other participant trusts to run code on its
   hosts. Give studies with different participants separate Hubs
   ([What job code can reach at a site](#what-job-code-can-reach-at-a-site)).

## :material-account-group-outline: 8. Division of responsibilities { #8-division-of-responsibilities }

SwarmMed does not manage the hosts it runs on. Agree on these responsibilities
before a study starts.

| Party | Responsible for |
|---|---|
| **Local IT at each site** | Disk encryption, firewall and VPN or overlay network, operating system and GPU driver updates, local storage and GPU allocation, backups, user accounts and permissions on the host and in the web interface, and incident response. Reviewing the training code before the site takes part. |
| **Coordinating site** | Running the FL server, provisioning the network and distributing the startup kits, monitoring training and failed rounds, coordinating software updates across sites, and triaging study-wide interruptions and security incidents with the affected sites' IT. |

## :material-alert-outline: 9. Residual risks { #9-residual-risks }

These risks remain even with the recommended posture:

* The coordinating site can read every model update in the default configuration.
* Shared model parameters can leak information about training data through model
  inversion, membership inference or gradient leakage.
* Every participant holds every participant's keys and can run code at every other
  site. A single compromised site compromises the study.
* Job code is not isolated from the Hub's secrets, other studies on the Hub, or the
  host's Docker API.
* Hub-to-hub traffic is not protected against an attacker on the network path
  unless peer certificate verification is configured.
* A malicious participant can degrade or backdoor the joint model.
* The audit log is tamper-evident only once an independent verifier is written and
  run, and it is not append-only.
* Certificates cannot be revoked before they expire.
