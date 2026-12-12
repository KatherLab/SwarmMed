---
icon: material/memory
title: Hardware
description: The resources the SwarmMed platform needs at each site, and what training your model adds on top.
---

# Hardware

This page helps you size the hosts of a study. It separates two things that are easy to confuse:

* **Platform overhead** is what SwarmMed itself needs at a site: the web interface, task queue, database, object store and orchestration. It is modest and largely independent of the study.
* **Training compute** is what your model and data need. SwarmMed adds little to it. A site needs roughly what it would need to train the same model on its own data.

A site that trains needs both. A coordinating site that does not train needs only the first.

## :material-speedometer: Platform overhead (measured) { #platform-overhead-measured }

The platform itself needs no GPU. All its services together used about 3.5 GiB of memory in a `docker stats` snapshot on a coordinating host. No training job was running, but the CLI was provisioning a network at the time. One snapshot is not a steady state, so treat the figures as a guide.

| Service | Memory | Note |
|---|---|---|
| Web application | 956 MiB | Django and Gunicorn, 4 workers. Includes a running CLI process |
| Task worker | 1.4 GiB | Celery, 8 concurrent slots |
| Object store | 628 MiB | MinIO |
| Cache and broker | 301 MiB | Redis |
| Database | 129 MiB | PostgreSQL 15 |
| Sandbox daemon | 44 MiB | Docker-in-Docker for site scripts |
| Docker API proxy | 20 MiB | |
| Reverse proxy, certificates | 12 MiB | nginx and certbot |
| Connection pooler | 3 MiB | PgBouncer |
| **Total** | **≈ 3.5 GiB** | |

In the same snapshot the web application used 92% of one core for the provisioning step. All other services together used under 5%.

### Disk

| Item | Size | Where |
|---|---|---|
| Application image (shared by web application and worker) | 19.9 GB | Every host that runs SwarmMedHub |
| Python environment from `make install` | 9.6 GiB | Every host with a SwarmMed installation |
| Breast-MRI runtime image | 15.6 GB (5.2 GB download) | Every host that runs a FLARE container, including the coordinating host, because the FL server runs from the same image |

Workspaces, imported data and results come on top.

### Suggested platform sizes

| | Cores | RAM | Disk | GPU |
|---|---|---|---|---|
| Minimum | 4 | 8 GB | 100 GB | none |
| Recommended | 8 | 16 GB | 500 GB SSD | none |

Both are estimates from the measurements above, not tested configurations. The recommended size leaves headroom for concurrent jobs, result files and the sandboxed site scripts.

!!! note "FLARE containers run on the local Docker daemon"
    The platform starts FLARE containers through the Docker daemon of the host it runs on. Starting them on another machine is untested. Only the client container needs the GPU and the data.

## :material-chip: Training compute by use case { #training-compute-by-use-case }

The figures are per training site. Only the tabular, ECG and 3D MRI rows come from runs, and only partly from measurements. The other rows are starting points. Confirm them for your model.

| Use case | Example model | GPU | VRAM | RAM | Local data | Source |
|---|---|---|---|---|---|---|
| Tabular or clinical variables | 3-layer MLP, ~2.7 k parameters (~11 kB) | not required | n/a | 4 GB | 56 kB (example data) | Trained on CPU. RAM indicative |
| 12-lead ECG | 1-D CNN, 79,169 parameters | not required | n/a | not measured | 72–122 MiB per site | Trained on CPU at three hospitals. Data measured |
| 2D imaging, moderate cohort | ResNet-50 or ViT-B at 224² | 1 × 12 GB | 8–12 GB | 16 GB | 10–100 GB | Indicative |
| Digital pathology, slide level | Attention-MIL over pre-extracted features | 1 × 12 GB | 6–10 GB | 32 GB | 0.5–5 TB for slides | Indicative |
| **3D MRI classification** | **MST (DINOv2 ViT-S/14 with slice fusion), unilateral** | **1 × 24 GB** | **2.5–2.6 GiB measured** | **32 GB** | **1.8–6.8 GiB per site** | **VRAM and data measured. GPU size and RAM recommended** |
| 3D segmentation | 3D U-Net at 128³ | 1 × 24–48 GB | 16–40 GB | 64 GB | 0.1–1 TB | Indicative |

**CPU-only training** works for small models. The tabular example and the ECG template trained on CPUs only ([Scalability benchmark](scalability-benchmark.md), [Deployment across three hospitals](deployment-across-three-hospitals.md)).

**The 3D MRI example.** The 24 GB GPU is a recommendation. While training, each site used 2.5–2.6 GiB of GPU memory (`nvidia-smi` samples) at 79–94% utilization. The model as configured would probably fit on a smaller card, but it has only been run on 24 GB and 48 GB cards. At three hospitals each installation was limited to 28 GB of memory. That was enough only after the number of data-loader workers was capped at 16 (`SWARMMED_MAX_LOADER_WORKERS` in `experiments/duke_mst_cli/`). With one worker per logical CPU, a 36-CPU host ran out of memory. See the [Breast MRI worked example](breast-mri-worked-example.md) and [Deployment across three hospitals](deployment-across-three-hospitals.md).

!!! warning "Long rounds and large models"
    NVIDIA FLARE aborts a job when no site reports progress or status within its deadlines. A long local training round, or a large checkpoint sent over a slow link, can exceed them. SwarmMed exposes variables that raise these limits, such as `SWARMMEDHUB_SWARM_PROGRESS_TIMEOUT`. See [Settings](server-failover.md#settings) and, for resumed runs, [Resuming over a slow link](server-failover.md#resuming-over-a-slow-link).

## :material-swap-vertical: Network traffic per round { #network-traffic-per-round }

Traffic per round depends on the model size and the number of sites. In each round, a randomly chosen site aggregates. It receives the model of every other site and sends the new aggregate back to each. The coordinating host relays client-to-client messages ([Threat model](threat-model.md)), so plan for these volumes:

| Host | Per round, in each direction |
|---|---|
| Coordinating host | About 2 × (sites − 1) × model size |
| Training site | About one model, or (sites − 1) models in a round in which it aggregates |

Multiply by the number of rounds for a whole run. For example, the 94 MB MST model with three sites and 20 rounds gives about 7.7 GB per direction at the coordinating host, including the final model.

For small models, protocol and control traffic dominate instead. With a tabular model of about 11 kB, the FL server exchanged about 0.7 MB per round at three sites and about 20 MB per round at twenty sites ([Scalability benchmark](scalability-benchmark.md)).

## :material-hospital-building: Sizing a consortium { #sizing-a-consortium }

Recommendations for a study like the breast-MRI example, not measured configurations:

| Role | Cores | RAM | GPU | Disk |
|---|---|---|---|---|
| Coordinating site (platform and FL server, no training) | 8 | 16 GB | none | 500 GB |
| Training site (platform and training) | 16 | 32 GB | 1 × 24 GB | data + 100 GB |
| Evaluation or analysis host | 8 | 32 GB | 1 × 12 GB | data + 100 GB |

A coordinating site trains too, unless the network is created without a local client. The web interface always adds the coordinating host as a training site. The CLI does so unless you pass `--no-local-client`.

One installation can host several projects and networks, so you pay the platform overhead once per site, not once per study.

!!! warning "Stop networks you do not use"
    A job-monitoring task runs every minute, one pass at a time. A pass occupies one of the worker's eight slots and opens a blocking admin session, one after another, to every network that is provisioned, starting or running. As networks accumulate, each pass takes longer and job status updates lag. Stop networks that are not in use ([Scalability benchmark](scalability-benchmark.md)).
