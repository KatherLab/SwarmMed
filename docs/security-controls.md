---
icon: material/lock-outline
title: Security controls
description: The security controls SwarmMedHub implements, how they work, and their known limitations.
---

# Security controls

This page lists the security controls of a single SwarmMedHub installation, how
each one works, and where it falls short. It is for the IT and security staff who
install and operate a Hub. What leaves a site during training, which adversaries
are considered and what is not implemented are covered in the
[Threat model](threat-model.md).

!!! warning "Pre-release software"
    SwarmMedHub has not had an external security audit or penetration test. Use it
    with caution in sensitive environments.

!!! note "Shared responsibility"
    The security of a study also depends on each participant's own infrastructure
    and practices ([Threat model](threat-model.md#8-division-of-responsibilities)).

## :material-server-network: Infrastructure and network { #infrastructure-and-network }

A SwarmMedHub installation runs as a set of Docker containers on one host,
connected by Docker networks.

### Internal TLS (private PKI)

`make generate-certs`, which `make start` also runs, creates a private root CA and
issues server certificates for MinIO, PostgreSQL, PgBouncer, Redis and nginx.

| Item | Value |
|---|---|
| CA certificate validity | 10 years |
| Service certificate validity | 365 days |
| CA private key | Encrypted with a passphrase that the script asks for, or takes from `CA_PASSPHRASE` |
| Renewal | None automatic. Every `make start` replaces the CA and all service certificates. |

- **Server-authenticated TLS.** The application and worker containers trust this CA
  and check the service certificates: Redis with `ssl_cert_reqs=required`, MinIO
  through `AWS_CA_BUNDLE`, and PostgreSQL with `sslmode=verify-full` when
  `DEBUG=False` (`sslmode=require` when `DEBUG=True`). Clients authenticate with
  passwords or access keys, not certificates, so this is not mutual TLS.
- **TLS-only services.** PostgreSQL accepts TCP connections only over TLS (`hostssl`
  in `pg_hba.conf`). Redis listens only on its TLS port. PgBouncer requires TLS from
  its clients. MinIO serves only HTTPS.
- **Web interface.** nginx accepts TLS 1.2 and 1.3 only (`ssl_protocols TLSv1.2
  TLSv1.3`, `ssl_ciphers HIGH:!aNULL:!MD5`) on ports 443 and 5085. Port 80
  redirects to HTTPS.
- **Unencrypted hops.** nginx forwards requests to the application server over plain
  HTTP. The application and worker reach the `docker-proxy` service over plain TCP
  on port 2375. Both hops stay on the host's Docker networks.

### Host Docker access

The application and worker start and stop the FL containers through the
`docker-proxy` service. It forwards requests to the host's Docker socket with read
and write access to the container, image, network, volume, build and exec APIs, and
it does not authenticate callers.

!!! danger "Docker API access is root on the host"
    Anyone who can run code in the application or worker container, or reach port
    2375 on `db_network`, controls the host. FL client containers use the host's
    network by default, so job code, which any holder of a study's admin identity
    can submit, can reach port 2375 as well ([FL runtime containers](#fl-runtime-containers)).
    A test confirmed that a container on the host network gets an answer from the
    proxy without authentication ([Server failover](server-failover.md#testing-status)).

### Script sandbox

User-provided validation, visualization and explainability scripts run in
short-lived containers.

- **Separate Docker daemon.** The containers run on a dedicated Docker-in-Docker
  service, `sandbox-dind`, not on the host's Docker daemon. `sandbox-dind` itself
  is a privileged container with the whole project directory mounted, including
  `.env` and `.secrets/`.
- **Mutual TLS.** The application connects to the `sandbox-dind` daemon with a
  client certificate and checks the daemon's certificate. These certificates come
  from the `docker:dind` image's own CA, not from the internal root CA.
- **Limits.** Each script container runs as an unprivileged user.

    | Script type | Memory | CPUs | Time limit |
    |---|---|---|---|
    | Validation, visualization, results visualization | 1 GB | 1 | 5 minutes |
    | Explainability | 2 GB | 2 | 15 minutes, at most 3000 s |

    Set the explainability limits with `SWARMMEDHUB_EXPLAIN_MEM_LIMIT`,
    `SWARMMEDHUB_EXPLAIN_CPUS` and `SWARMMEDHUB_EXPLAIN_TIMEOUT`
    ([Explainability](explainability.md#limits)). `sandbox-dind` itself is limited
    to 4 GB of memory.
- **Data access.** Scripts read the project's data from MinIO through presigned URLs
  listed in a read-only manifest.
- **Network reach.** `sandbox-dind` is not on `db_network`, so scripts **cannot
  reach PostgreSQL, Redis or `docker-proxy`**. It is connected to:
    - `sandbox_control`, an internal network shared with the application and
      worker, for the Docker API on port 2376.
    - `sandbox_internal`, an internal network shared with MinIO.
    - `sandbox_egress`, a bridge network with internet access.

    Scripts **can reach MinIO, the internet, and the `app` and `celery_worker`
    containers**. A script can send what it reads to other hosts. Treat scripts as
    project-level code.
- **Explainability output.** The worker stores an explainability run's output only
  if the script exited normally within the time limit and its bundle passes the
  checks: fixed file names, no links or special files, size limits, strict JSON,
  and every PNG decoded and re-encoded ([Explainability](explainability.md#how-it-works)).

!!! warning "Kernel modules on shared hosts"
    Because `sandbox-dind` is privileged, it can load modules into the host's
    kernel. Its Docker daemon tries to load `bridge` and `br_netfilter` at start,
    and its firewall rules can load netfilter modules. With `br_netfilter` loaded,
    traffic on every Linux bridge of the host passes through iptables, which can cut
    off other users' containers or virtual machines. On a shared host, compare
    `lsmod` before and after the first `make start`, and agree the installation with
    the host's administrators. There is no setting that prevents this.

### FL runtime containers

The FL server and client containers run the study's job code. Any holder of one of
the network's admin identities can submit it with custom code.

- **Mounts.** In a standard installation, SwarmMedHub starts every FL container with
  all of the application container's volumes (`--volumes-from swarmmedhub`). This
  includes the project directory with `.env` and `.secrets/`, all of `workspaces/`
  with every network's keys, `media/`, `tmp/` and the client certificate for
  `sandbox-dind`. A Hub that runs outside containers mounts only the participant's
  own kit folder. The data adapter loads the mounted `.env` into the training
  process.
- **User.** The containers run as root.
- **Network.** Client containers use the host's network by default on Linux. They
  reach what the host reaches, including services on its loopback address and the
  Hub's Docker networks. The server container shares the network's Docker network
  with the application, worker and MinIO.

Job code is therefore not contained. It can read the Hub's secrets and every study
on that Hub ([Threat model](threat-model.md#what-job-code-can-reach-at-a-site)).

### Overlay network (optional)

SwarmMedHub neither requires nor enforces an overlay network ([Networking](networking.md)).

- **Encryption.** On an overlay such as [NetBird](https://netbird.io/) or
  [Tailscale](https://tailscale.com/security/), traffic between sites is carried
  over WireGuard. FL traffic is protected by NVIDIA FLARE's mutual TLS either way.
- **Access control.** An overlay policy can limit the sites to the FL server's
  ports ([Networking](networking.md#limiting-the-sites-to-the-fl-ports)).
- **Status display.** A host-side script (`scripts/overlay_watcher.py`, started by
  `make overlay` or `make start`) runs `netbird status --json` and
  `tailscale status --json` without a shell, and writes the host's overlay
  addresses and states to `tmp/overlay_status.json` every 30 seconds. No overlay
  socket is mounted into any container.

### Database proxy (PgBouncer)

PgBouncer is deployed for connection pooling, but in the default configuration
(`DB_HOST=postgres`) Django connects to PostgreSQL directly and PgBouncer carries no
traffic.

- **SCRAM-SHA-256.** PgBouncer authenticates clients with SCRAM-SHA-256 over TLS.
  PostgreSQL requires SCRAM-SHA-256 passwords for connections from other
  containers.
- **Configuration files.** `scripts/setup_pgbouncer.py` writes `pgbouncer.ini` and
  `userlist.txt` with mode `0600` into a `0700` directory (`.secrets/pgbouncer/`).

### Secrets and start-up checks

- **Generated secrets.** `make env`, which `make start` also runs, generates random
  32-character passwords and random secret, field-encryption, backup and MinIO KMS
  keys. It writes `.env` with mode 600.
- **Start-up checks.** With `DEBUG=False`, Django refuses to start if `SECRET_KEY`,
  `FERNET_KEYS`, `BACKUP_ENCRYPTION_KEY`, `REDIS_PASSWORD` or the S3 credentials
  are missing, or if `BACKUP_ENCRYPTION_KEY` equals `SECRET_KEY`. The application
  and worker containers also refuse to start if the database password is the
  default `swarmmedhub` (override with `ALLOW_INSECURE_PGBOUNCER=1`).
- **Not checked.** The strength of these values is not checked, and the
  placeholders in `.env.template` are accepted. With `DEBUG=True`, none of the
  Django checks run, and missing S3 credentials fall back to
  `minioadmin`/`minioadmin`.
- **Production mode.** Run production deployments with `DEBUG=False`, the default.
  With `DEBUG=True`, PostgreSQL uses `sslmode=require` instead of `verify-full`, the
  session and CSRF cookies are not marked `Secure`, and Django shows detailed error
  pages.
- **Application image.** The images are built from the project directory
  (`COPY . .`). `.dockerignore` excludes `.env`, `.secrets/`, `workspaces/`,
  `results/` and `docker-compose.override.yml`. The containers get `.env` through
  `env_file` and the project directory through a bind mount.

## :material-application-outline: Application { #application }

### Access control (RBAC)

Each user has one of three roles: Admin, Developer or User. The roles are enforced
narrowly.

- **Role checks.** The in-app user management requires the Admin role or a Django
  superuser. The log viewer requires the Developer or Admin role.
- **Project membership.** Every other action requires a logged-in account and, for
  anything inside a project, authorship or membership of that project, whatever the
  role. This includes creating projects, importing data, provisioning and starting
  networks, running validation and training, and downloading startup packages and
  results. Actions on a network named in the URL are checked against the network's
  project. A network of another project is reported as not found.
- **Project boundaries.** No role grants access to projects the user is not a
  member of. Only emergency access bypasses membership.
- **Emergency access (break-glass).** A superuser can grant a user temporary access
  that bypasses role and project-membership checks. A grant made from the in-app
  user list is logged at `CRITICAL` level with the justification and expiry. An
  hourly task revokes expired grants.
- **Django admin.** Access to the Django admin is governed by `is_staff` and
  `is_superuser`, not by the role.
- **Command-line interface.** The `swarmed` CLI does not authenticate. It acts as
  the user named with `--user`, `SWARMED_USER` or the operating-system login, and
  needs only database access. Anyone who can run it on a Hub host, for example with
  `docker exec -w /app swarmmedhub python3 -m swarmed_cli.main …`, can act as any
  user.

!!! warning "Limits of emergency access"
    Access can outlast its expiry by up to an hour. The justification and the 1–24 h
    duration limit are enforced only by the web form. The server accepts a missing
    justification and any duration. Anyone who can edit profiles in the Django admin
    (by default, superusers) can set the flag there without a `CRITICAL` entry, and
    without an expiry date it never expires.

### Media files served without access checks

nginx serves `/media/` directly from the project's `media/` directory
(`location /media/` in `infrastructure/nginx/app.conf`). These requests do not
reach Django, so they get no login, project-membership or audit-log check. Anyone
who can reach the web ports and knows a file's path can download it. In the default
configuration, uploaded files are stored in MinIO, not in `media/`. Do not place
sensitive files in `media/`.

### Authentication

| Control | Behavior |
|---|---|
| **Login lockout** | django-axes counts failed logins per username and client IP address. After 5 failures, that username is locked out from that address for 1 hour. A successful login resets the count. |
| **Two-factor authentication** | Optional. Users can register a TOTP app with backup codes (`django-two-factor-auth`, `django-otp`). Users with a device must enter a code at login, also for the Django admin. |
| **Session timeout** | Sessions expire 30 minutes after the last request (`SESSION_COOKIE_AGE = 1800`, `SESSION_SAVE_EVERY_REQUEST = True`). The session cookie is discarded when the browser closes. |

Limitations:

- **Lockout.** The client address is the last `X-Forwarded-For` entry, which the
  bundled nginx appends and a client cannot forge. Guesses spread over many
  addresses are not limited. A request that reaches the application server
  directly, which containers on the internal Docker networks can do, sandboxed
  scripts included, can choose the address its failures are counted under.
- **Two-factor authentication** cannot be required for every user without a code
  change (for example `otp_required` on views, or two_factor's
  `AdminSiteOTPRequired`). The CLI does not use it.
- **Session timeout.** Pages that poll the server count as activity (the dashboard
  every 5 s, the training page every 3 s), so an open tab keeps the session alive.

### Audit logging and signing

- **Coverage.** The log records logins, logouts and failed logins. It records every
  POST, PUT, PATCH and DELETE request with a redacted copy of the submitted data,
  except login paths, requests that return 404 and the content of multipart
  uploads. Downloads of data files, results and startup packages are logged
  explicitly. Every creation or update of a platform record writes an automatic
  entry (`apps/common/signals.py`), except saves that only update training
  progress. Page views are not logged. CLI actions appear only where the service
  code logs them and in the automatic entries. Deletions and membership changes
  have no automatic entry, because the hooks in `apps/logs/signals.py` are never
  connected.
- **Delivery.** Entries are written asynchronously through Celery. An entry is lost
  if queueing or saving fails. `SWARMMEDHUB_DISABLE_ASYNC_LOGGING` turns database
  audit logging off.
- **Client address.** The stored IP address is the left-most `X-Forwarded-For`
  value, which a client can choose. The login messages name `REMOTE_ADDR`, which
  behind nginx is nginx's own address.
- **Chaining.** Each entry stores an HMAC-SHA256 signature over its ID, timestamp,
  user ID, category, message and the previous entry's signature. It does not cover
  level, source, context data, IP address, user agent, path, or project and network
  links. The key is a random 64-character key in the database (`LogSigningKey`)
  followed by `SECRET_KEY`.
- **Limits.** SwarmMedHub ships no tool that verifies the chain. Concurrent writers
  can fork it, and entries of deleted users no longer verify. The log is designed to
  be tamper-evident, but tampering is detectable only once an independent verifier
  has been written and run.

### Vulnerability management

- **Scans.** Contributors run Bandit and Snyk locally
  ([Local security scans](#local-security-scans)). Neither runs in CI, there is no
  Snyk monitoring, and no scan reports are kept in the repository. `# nosec`
  annotations mark reviewed Bandit findings.
- **Framework defaults.** [Django](https://docs.djangoproject.com/en/stable/topics/security/)
  template auto-escaping, CSRF middleware and the ORM protect against XSS, CSRF and
  SQL injection.
- **CSRF exemptions.** Two endpoints used by other Hubs, status gossip and
  participant status, are exempt from CSRF checks and accept the network's shared
  token instead.

## :material-database-outline: Data { #data }

### Encryption at rest

- **MinIO (S3).** Uploaded datasets, project code and scripts, plots, training
  results synchronized from the FL workspaces, and copies made when a file is
  renamed are stored with SSE-S3 (AES-256) under MinIO's built-in KMS key
  (`MINIO_KMS_SECRET_KEY`). Each write requests the encryption. No bucket-default
  encryption is configured. The KMS key is in `.env` on the same host, so SSE-S3
  does not protect against anyone who can read the project directory.
- **Database fields.** Selected fields are encrypted with Fernet (AES-128-CBC with
  HMAC-SHA256) by `EncryptedCharField` and `EncryptedTextField`
  (`apps/common/fields.py`), with keys derived from `FERNET_KEYS` by HKDF-SHA256.
  Encrypted fields are the profile fields (full name, address, ZIP code, city,
  country, phone number), the emergency-access justification, audit-log messages,
  chat messages and board posts, explanation review notes, project secrets and
  gossip tokens. Django's user table (username, first and last name, email
  address) is not encrypted.
- **Backups.** Archives are encrypted ([Backup and restore](#backup-and-restore)).
- **Volumes.** The platform does not encrypt the PostgreSQL volume or the files on
  disk. Put Docker's data root (with the `postgres_data` and `minio_data` volumes)
  and the project's `workspaces/`, `media/`, `tmp/` and `.secrets/` directories on
  encrypted volumes (LUKS, FileVault). `workspaces/` holds the startup kits,
  including private keys, and the training results.

### Backup and restore

- **Configuration.** Create backup configurations in the Django admin (Backup
  Configurations). None exists by default. Backups run daily at 02:00 UTC for every
  active configuration and can be started manually. An archive contains a database
  dump, the `media/` directory and every object in the S3 bucket.
- **Encryption.** Each `tar.gz` archive is encrypted with Fernet, key derived from
  `BACKUP_ENCRYPTION_KEY` with SHA-256, before it is stored on a local path or in
  S3.
- **Archive inspection.** A restore refuses archives with links or members that
  would extract outside the temporary restore directory. The restore then drops and
  recreates the database, replaces `media/` and overwrites S3 objects.

### Data retention and purging

- **Automated purge.** Daily tasks delete validation, visualization and
  results-visualization runs, training results with their files, training jobs and
  networks older than `DATA_RETENTION_DAYS` (default 2190 days). Project-category
  audit entries, which include logins and access events, are deleted after
  `SECURITY_LOG_RETENTION_DAYS` (default 365), other entries after
  `DATA_RETENTION_DAYS`. The IP-address column is cleared after
  `IP_ANONYMIZATION_DAYS` (default 90). IP addresses in message text and in the
  django-axes tables are not anonymized.
- **Uninstalling.** `make deinstall` deletes the database and object-store volumes,
  and with them the audit log, without asking for confirmation.

## :material-hub-outline: Decentralized learning { #decentralized-learning }

Federated training runs on [NVIDIA FLARE](https://nvidia.github.io/NVFlare/security/).
The [Threat model](threat-model.md) describes it in full. In short:

- Sites exchange model parameters, minimal metadata (round number, step count) and
  orchestration messages. Raw data never leaves a site, provided the study's own
  code is trusted, because that code runs with data and network access.
- Clients and admin consoles connect to the FL server with mutual TLS under a
  per-study CA. NVIDIA FLARE's internal connections at each site are unencrypted.
- The startup package gives every site every participant's keys and admin
  identity. Verify its fingerprint at import
  ([Verifying the startup package](networking.md#verifying-the-startup-package)).
- Differential privacy and homomorphic encryption are not configured.

!!! warning "The coordinating host can read model updates"
    Model updates are relayed through the FL server and, in the default
    configuration, are not end-to-end encrypted. See
    [Threat model](threat-model.md#3-the-coordinating-host-sees-model-updates-default-configuration).

## :material-gavel: Compliance { #compliance }

### HIPAA technical safeguards

SwarmMedHub implements controls relevant to the HIPAA Security Rule
(45 CFR 164.312), with the limits described on this page. It has not been assessed
for HIPAA compliance. Compliance depends on the operating institution's
configuration and procedures.

| Safeguard | Implementation |
|---|---|
| Unique identification | Unique username and UUID per account. Audit entries record the acting account. CLI actions are attributed to whichever user the caller names. |
| Emergency access | Break-glass grants ([Access control](#access-control-rbac)). |
| Automatic logoff | 30-minute session timeout ([Authentication](#authentication)). |
| Encryption | At rest: [Encryption at rest](#encryption-at-rest). In transit: TLS for browsers (1.2 or 1.3), PostgreSQL, Redis, MinIO and NVIDIA FLARE client and admin connections. |

Hub-to-Hub HTTPS calls do not verify the peer's certificate unless you set
`SWARMMEDHUB_SKIP_PEER_SSL_VERIFY=false` for both `app` and `celery_worker` in
`docker-compose.override.yml`. Do not put it in `.env`, because `make env` drops
variables that the template does not contain. The generated web certificate names
only local names and addresses, not the site's address.

### GDPR

- **Data minimization.** Training data stays at each site. Only model parameters,
  metadata and status messages are exchanged ([Decentralized learning](#decentralized-learning)).
- **Right of access.** Users can download their account and profile data, their
  own audit-log entries and the metadata of projects they authored as JSON from
  their settings page.
- **Right to erasure.** Users can delete their own account. This removes the user,
  their profile and every project they authored, with its stored files, networks and
  audit entries, including other members' entries. Their remaining audit entries
  are pseudonymized, but the message text, which can contain the username, is kept.
  django-axes records, data contributed to other users' projects and existing
  backups are not removed. When an administrator deletes a user, the stored files
  of that user's projects stay in the object store.
- **Right to restriction.** An administrator can set `is_restricted` on a user in
  the Django admin. The user then sees only the privacy policy and sign-out. Other
  users, running jobs and the CLI can still process data the user contributed.
- **Consent.** There is no self-registration. Administrators create accounts. At
  first login, users must accept the Terms and the Privacy Policy, and the dates
  are stored.

## :material-cog-outline: Operations { #operations }

### Key rotation

- **Audit-log signing key.** Rotate the database part of the key:

    ```bash
    docker exec -w /app swarmmedhub python3 manage.py rotate_signing_key
    ```

    Old keys stay in the database, so earlier entries remain checkable. The active
    key is cached for up to an hour. Nothing rotates it on a schedule. Changing
    `SECRET_KEY` makes all existing signatures unverifiable.
- **Field encryption keys.** `FERNET_KEYS` is a comma-separated list. The first key
  encrypts, and all keys are tried for decryption. Put a new key first to rotate.
  A value is re-encrypted only when its record is saved again. Removing a key that
  still protects stored values makes those fields show the encrypted token.
- **Backup key.** Changing `BACKUP_ENCRYPTION_KEY` makes existing backups
  unreadable. Keep the old value as long as its backups are kept.
- **MinIO KMS key.** `MINIO_KMS_SECRET_KEY` is a single static key with no rotation
  procedure. Do not replace it in `.env`, or MinIO cannot decrypt existing objects.
  Plan any rotation with MinIO's KMS documentation first.

### Local security scans

Run these from the repository root:

```bash
# Dependency and source analysis
snyk test --json-file-output=snyk_report.json
snyk code test --json-file-output=snyk_code_report.json

# Python static analysis
bandit -r apps core manage.py -f json -o bandit_report.json
```
