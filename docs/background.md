---
icon: material/book-open-variant
title: Background
description: What swarm learning is, how NVIDIA FLARE's swarm workflow runs a SwarmMed study, and which services each SwarmMed installation runs.
---

# Background

This page explains the concepts behind SwarmMed for anyone who installs, operates or evaluates it. It covers what swarm learning is, how NVIDIA FLARE's swarm workflow runs a study, and which services each SwarmMed installation runs.

SwarmMed makes decentralized machine learning on sensitive medical data usable through a web interface and a CLI. Each institution trains on its own data, and only model parameters are exchanged. That reduces data movement.

## :material-hub-outline: Swarm learning { #swarm-learning }

### What swarm learning is

Swarm learning is a decentralized form of federated learning. Model training and aggregation run at the participating sites instead of on a central server.[^flare-swarm] The sites share model parameters, not raw data. Each site gets a model trained on all sites' data while every dataset stays where it is.

The term comes from Warnat-Herresthal et al., who described swarm learning as edge computing combined with blockchain-based peer-to-peer coordination, without a central coordinator.[^hpe-paper] HPE's implementation uses a blockchain to coordinate the peers.[^hpe]

!!! note "SwarmMed is not HPE Swarm Learning"
    SwarmMed has no blockchain, and its training traffic does not go from peer to peer. It uses NVIDIA FLARE's client-controlled swarm workflow. An FL server coordinates the run and relays every message between sites. SwarmMed assumes a consortium of institutions that have vetted and trust one another. It is not designed for participants that do not ([Threat model](threat-model.md#4-adversaries-considered)).

### Why it matters for medical data

Medical data often may not leave the institution that holds them, and moving large datasets such as imaging studies is costly. Swarm learning gives you:

* **Data stay at each site.** Raw data, labels and patient identifiers are not part of any message SwarmMed sends between sites. Each site keeps control of its own storage.
* **A shared model.** Each site contributes to, and receives, a model trained on all participants' data.
* **No permanently privileged aggregator.** A randomly drawn site aggregates each round. The FL server computes no aggregate.

### How SwarmMed runs the swarm workflow

SwarmMed uses NVIDIA FLARE's swarm (client-controlled) workflow.[^flare-swarm] Training runs in rounds:

1. Each round, a site is drawn at random to aggregate. The same site can be drawn several rounds in a row.
2. Every site trains on the current global model with its own data.
3. Every site sends its result to the aggregating site.
4. The aggregating site waits for every site's result, computes a weighted average and applies it to the global model. That model is the starting point of the next round.
5. The loop repeats until the configured number of rounds is done.

SwarmMed configures every site to train and to be eligible as the aggregator. Every site must report its result in every round. Algorithmically this is federated averaging, except that a randomly drawn client computes the aggregate instead of the server.

??? info "The workflow step by step (FLARE terminology)"
    - The `starting_client` starts the workflow. It loads the initial model with the `persistor` and prepares the initial training parameters with the `shareable generator`.
    - It draws a client at random as the `aggregation_client` for the round.
    - It broadcasts the "learn" task to all `training_clients` and the `aggregation_client`. The task header carries the aggregation client's name and the round number.
    - Each training client runs the executor configured for the train task and sends its result to the aggregation client, through the server.
    - The aggregation client builds the current global model with the `shareable generator` and sets up a Gatherer that passes each incoming result to the aggregator. The aggregation client can also be a training client.
    - When all participating sites' results have arrived, the aggregation client aggregates them and applies the result to the global model.
    - If rounds remain, it draws the next aggregation client, prepares the training parameters and broadcasts the next "learn" task.
    - After the last round, it broadcasts the final result to all `result_clients` and asks the client with the best result to distribute the best model.

    In SwarmMed jobs, a best model is selected only if the training script reports an `accuracy` value where the model selector looks for it. Otherwise the final model is the last-round model ([SwarmMed and NVIDIA FLARE](swarmmed-and-nvidia-flare.md#division-of-responsibility)).

``` mermaid
sequenceDiagram
    participant SC as Starting Client
    participant Persistor
    participant SG as Shareable Generator
    participant TCs as Training Clients
    participant AC as Aggregator Client
    participant RCs as Result Clients
    participant BestClient as Best Result Client

    note over SC,BestClient: Every message between clients is relayed by the FL server (not shown).

    %% Initialization
    SC->>Persistor: Load initial model
    Persistor-->>SC: Returns initial model
    SC->>SG: learnable_to_shareable (prepare params)
    SG-->>SC: Returns initial training params
    SC->>SC: Randomly select Aggregator Client (AC) for Round 1

    %% Round Starts
    SC->>TCs: Broadcast "learn" task (params, round number, AC info)
    SC->>AC: Broadcast "learn" task (params, round number, AC info)

    %% Aggregator Client Setup
    AC->>SG: shareable_to_learnable (get current global model)
    SG-->>AC: Returns current global model
    AC->>AC: Setup Gatherer to wait for results

    %% Training and Contribution
    par Training
        TCs->>TCs: Execute local training
    and Aggregator Waits
        AC->>AC: (Can also perform training if configured)
    end

    TCs-->>AC: Send training result
    loop For each training result received
        AC->>AC: Fire BEFORE_CONTRIBUTION_ACCEPT event
        AC->>AC: aggregator.accept(result)
        AC->>AC: Fire AFTER_CONTRIBUTION_ACCEPT event
    end
    note right of AC: SwarmMed waits for all sites, but server deadlines may abort the job.

    %% Aggregation
    AC->>AC: Fire BEFORE_AGGREGATION event
    AC->>AC: aggregator.aggregate()
    AC-->>AC: Receives aggregation result
    AC->>AC: Fire AFTER_AGGREGATION event

    AC->>SG: shareable_to_learnable (apply aggregated result)
    SG-->>AC: Returns new global model

    %% Check for Completion
    alt Not all rounds completed
        AC->>AC: Randomly select next Aggregator Client
        AC->>SG: learnable_to_shareable (prepare next round params)
        SG-->>AC: Returns next round params
        AC->>TCs: Broadcast "learn" task for new round
        note over AC, TCs: Workflow repeats for the next round.
    else All rounds completed
        AC->>RCs: Broadcast final result
        AC->>AC: Determine which client has the best result
        AC->>BestClient: Request distribution of best model
        BestClient->>RCs: Distribute best model
    end
```

## :material-server-network: Platform services { #platform-services }

### MinIO object storage

MinIO[^minio] is a self-hosted, S3-compatible object store. Each installation runs its own MinIO, so data imported at a site stay on that site's storage. It holds the project's training code and scripts, datasets imported through the web interface or CLI, plots, and training results synchronized from the FL workspaces. Training data can instead be read from a local directory that is never copied into MinIO ([Threat model](threat-model.md#where-training-data-is-read)).

* SwarmMedHub connects to MinIO over TLS and requests server-side encryption (SSE-S3) with MinIO's built-in key ([Security controls](security-controls.md#encryption-at-rest)).
* SwarmMed configures no MinIO per-user policies or audit logging. The platform uses the root credentials from `.env`.
* MinIO no longer publishes community images. SwarmMed builds release `RELEASE.2025-09-07T16-13-09Z` from its pinned upstream source.

### PostgreSQL and Redis

PostgreSQL stores users, projects, networks, training jobs and the audit log. Redis is the Celery task queue and cache. Both sit on an internal network that the script sandbox cannot reach.

### Django web interface

Django[^django] runs SwarmMedHub's web interface and the services that the web interface and the CLI share: the data model, authentication, the admin pages and the background tasks handed to Celery. Django's template auto-escaping, CSRF middleware and parameterized ORM queries protect against XSS, CSRF and SQL injection. SwarmMedHub exempts two endpoints from CSRF checks. Other sites' web interfaces call them with the network's shared token instead ([Security controls](security-controls.md#vulnerability-management)).

### Script sandbox

User-provided validation and visualization scripts run on a separate Docker-in-Docker daemon (`sandbox-dind`) in short-lived containers with CPU, memory and time limits. The sandbox network is separate from the internal database network, so scripts cannot reach PostgreSQL, Redis or the Docker socket proxy. They can reach MinIO, the internet and the `app` and `celery_worker` containers ([Security controls](security-controls.md#script-sandbox)).

### NetBird and Tailscale overlay networks

NetBird[^netbird] and Tailscale[^tailscale] build a private network of WireGuard tunnels between enrolled hosts, which then reach each other at stable overlay addresses. A coordination service enrols the hosts, distributes keys and addresses, and distributes access policies. A policy can limit the sites to the FL server's ports.

Federated training does not need an overlay network. Each FL client connects out to the FL server, and clients do not connect to each other. Training needs only a stable IPv4 address for every participant and a path from the clients to the server. SwarmMedHub uses the overlay address in two places:

* The network form proposes the host's overlay address as the FL server's address.
* A site's web interface recognises itself among a network's participants by it.

| | NetBird | Tailscale |
|---|---|---|
| Coordination service | Open source, can be self-hosted. Client under BSD-3-Clause, management, signal and relay servers under AGPL-3.0 since v0.53.0. | Run by Tailscale Inc., cannot be self-hosted. Headscale is a third-party alternative, not tried with SwarmMed. |
| Recommended | Yes, with a self-hosted management server | Supported |

[Networking](networking.md) compares the options and describes what has been tested.

## :material-sitemap-outline: Architecture { #architecture }

Every participating site runs its own SwarmMed installation on its own host.

| Component | Role |
|---|---|
| SwarmMedHub (Django) | Web interface for projects, data import, network provisioning, training and results. nginx serves it over HTTPS on ports 5085 and 443. |
| `swarmed` CLI | The same workflow on the command line. It runs inside the web interface's application container and calls the same services. |
| Celery worker | Runs long background tasks: data synchronization, script execution, network start-up and training monitoring. |
| PostgreSQL | The database: users, projects, networks, training jobs and the audit log. |
| Redis | Task queue and cache for Celery. |
| MinIO | S3-compatible object storage for imported datasets, project code and scripts, plots and synchronized training results. |
| Sandbox (`sandbox-dind`) | A separate Docker daemon that runs user-provided validation and visualization scripts in short-lived containers with CPU, memory and time limits. See [Platform services](#platform-services). |
| NVIDIA FLARE | The runtime for decentralized training. It issues each study's certificates, runs the FL server and FL clients in containers, and carries out the swarm workflow. |
| Overlay network (optional) | NetBird (recommended) or Tailscale between the sites. See [Networking](networking.md). |

``` mermaid
graph TD
    User((User)) -->|HTTPS 5085 / 443| Nginx[nginx]
    Nginx -->|HTTP| Web[Django Web Interface]
    Web <-->|ORM| DB[(PostgreSQL)]
    Web <-->|S3 API| Storage[MinIO Object Storage]
    Web -->|Enqueue Task| TaskQueue[Redis]
    TaskQueue <--> Worker[Celery Worker]

    subgraph "Script Sandbox"
        Worker -->|mTLS| SandboxDaemon[Sandbox-dind]
        SandboxDaemon -->|Run| SandboxContainer[Ephemeral Container]
        SandboxContainer -->|Presigned URLs| Storage
    end

    subgraph "NVIDIA FLARE, one study"
        Worker -->|Start container, admin API| FlareServer[FL Server]
        ClientA[FL Client, site A] <-->|mTLS| FlareServer
        ClientB[FL Client, site B] <-->|mTLS| FlareServer
        ClientC[FL Client, site C] <-->|mTLS| FlareServer
    end
```

The diagram shows the coordinating site, whose installation runs the FL server. Each site starts its own FL client from its own installation. The clients connect only to the FL server, never to each other. The server relays every message between clients, model updates included.

[^hpe-paper]: Warnat-Herresthal, S., Schultze, H., Shastry, K.L. et al. Swarm Learning for decentralized and confidential clinical machine learning. Nature 594, 265–270 (2021). [https://doi.org/10.1038/s41586-021-03583-3](https://doi.org/10.1038/s41586-021-03583-3)
[^hpe]: [https://www.hpe.com/us/en/what-is/swarm-learning.html](https://www.hpe.com/us/en/what-is/swarm-learning.html)
[^flare-swarm]: NVIDIA FLARE 2.7.1 documentation, client-controlled workflows: [https://nvflare.readthedocs.io/en/2.7.1/programming_guide/controllers/client_controlled_workflows.html#swarm-learning](https://nvflare.readthedocs.io/en/2.7.1/programming_guide/controllers/client_controlled_workflows.html#swarm-learning)
[^minio]: [https://min.io/](https://min.io/)
[^django]: [https://www.djangoproject.com/](https://www.djangoproject.com/)
[^netbird]: [https://netbird.io/](https://netbird.io/)
[^tailscale]: [https://tailscale.com/](https://tailscale.com/)
