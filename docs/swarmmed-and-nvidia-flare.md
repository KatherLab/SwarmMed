---
icon: material/link-variant
title: SwarmMed and NVIDIA FLARE
description: What NVIDIA FLARE provides, what SwarmMed adds on top of it, and when to use FLARE alone.
---

# SwarmMed and NVIDIA FLARE

This page explains how SwarmMed relates to NVIDIA FLARE. Read it to decide whether you need SwarmMed or FLARE alone and to understand what "decentralised" covers.

SwarmMed does not replace NVIDIA FLARE and does not implement a learning algorithm. FLARE provides the decentralised runtime. SwarmMed adds the orchestration, provisioning, data management and interfaces that a clinical consortium needs around it.

## :material-account-group-outline: Division of responsibility { #division-of-responsibility }

The FLARE column describes NVIDIA FLARE. The FL server and clients run whatever FLARE build their runtime image contains, which can differ (see [Version dependency](#version-dependency)).

| Dimension | NVIDIA FLARE provides | SwarmMed adds |
|---|---|---|
| **Network architecture and decentralization** | The client-controlled swarm workflow (`SwarmServerController`, `SwarmClientController`). Clients train and aggregate. Each round the aggregating client is drawn at random. gRPC with mutual TLS and per-participant X.509 certificates. Optional end-to-end encryption of client-to-client messages (`private_p2p`). | Configures the workflow: every site trains, every site is eligible to aggregate, and every site's result is required each round. Turns `private_p2p` off unless `SWARMMEDHUB_PRIVATE_P2P` is set. Adds no new aggregation or communication algorithm. |
| **Project configuration and provisioning** | `nvflare provision` with a project YAML, or the FLARE Dashboard, where sites register and download their own startup kits. | Generates the project definition from a form or CLI arguments and runs `nvflare provision`. Exports one startup package (web download or `swarmed network export-package`) that the lead site hands to the other sites out of band. Each site imports it. |
| **Workflow orchestration and deployment** | The Job API. Startup scripts in each kit. Optional Docker Compose and Helm files and Docker and Kubernetes job launchers. Operators start, monitor and stop each site's processes themselves. | Generates the job from the study's configuration, so nobody writes job JSON. Starts, monitors and stops the server and client containers on its own host, with GPU and host-network handling, image pinning and per-site environment variables. Reads the number of rounds from `SWARMMEDHUB_SWARM_ROUNDS` or the training script's `SWARM_ROUNDS` (default 10). |
| **Data management** | Assumes the training script finds its data. | Registers site data and either streams it to the training container or mounts a local directory read-only (`DATA_DIR`). Runs the project's `validation.py` and `visualization.py` against the site's data in the script sandbox (1 CPU, 1 GiB RAM, 300 s) and records the outcome. |
| **User interface** | Admin console (`fl_admin.sh`), the FLARE Python API, the `nvflare` CLI, experiment-tracking integrations (TensorBoard, MLflow, Weights & Biases), and the FLARE Dashboard for project setup, registration and kit download. The Dashboard does not manage data, jobs or results. | A full-lifecycle web interface (SwarmMedHub) and a CLI (`swarmed`) over the same backend: projects, data, network, training and results. |
| **Results and administration** | Artefacts on disk in the workspace. Role-based authorisation of admin users (`project_admin`, `org_admin`, `lead`, `member`) fixed at provisioning. A per-site `audit.log` of admin commands and job events. No study or membership model and no two-factor authentication. | Synchronises artefacts to the project store and lists them for download. Shows training progress and logs. Displays plots from the project's `results_visualization.py` and runs `explainability.py` in the sandbox ([Explainability](explainability.md)). Adds projects, membership and roles, an audit log and two-factor authentication. |
| **ML libraries** | Framework-agnostic Client API, with PyTorch (`PTFileModelPersistor`), NumPy (`NPModelPersistor`) and Lightning integrations. | Picks the persistor from the training script's imports. PyTorch, Lightning, Transformers, MONAI, TensorFlow and Keras get `PTFileModelPersistor`. Other scripts get `NPModelPersistor`. Copies a thin wrapper around `nvflare.client` (`flare_adapter.py`) into every job. Only PyTorch jobs can be resumed. |

### Aggregation and model selection

SwarmMed does not change FLARE's aggregation algorithm. It selects FLARE's `InTimeAccumulateWeightedAggregator` for full model weights, with no per-site weights. Each update is weighted by the `NUM_STEPS_CURRENT_ROUND` value its client reports, or by 1 if none is reported.

!!! note "Weighting follows what the training script reports"
    Under FLARE's Lightning integration the reported value is Lightning's estimate of the optimiser steps (`trainer.estimated_stepping_batches`). It tracks the sample count only when batch size and epochs are the same at every site.

SwarmMed wires FLARE's `SimpleIntimeModelSelector` into the job. The selector looks for an `accuracy` value at the top level of each update's metadata. The Client API never puts reported metrics there. Unless your training script adds that value itself, no best model is selected and the final model is the last-round model.

## :material-hub-outline: What "fully decentralised" means here { #what-fully-decentralised-means-here }

In SwarmMed, **data custody, local training and rotating aggregation are decentralised**:

* Each site keeps its data on its own storage.
* Each site trains on its own data.
* Each round a client drawn at random computes the aggregate. The same client can be drawn several rounds in a row. No central site computes the aggregate, and no aggregator is permanently privileged.

**Governance, provisioning and message relay are not decentralised:**

* **An FL server coordinates the run.** It receives job submissions and admin commands, deploys the job, sends the configuration and start tasks, watches the clients' status reports, and ends the workflow. It aborts the job when a time limit is exceeded or a client reports an error (see [Settings](server-failover.md#settings)). The clients advance the rounds themselves. The server holds no training data and computes no aggregate, but it must be running.
* **The server relays every client-to-client message.** The startup kits do not allow direct connections between clients (`allow_adhoc_conns: false`), so every model update passes through the coordinating host. FLARE can encrypt the tasks and results that carry model weights end to end with the recipient's certificate (`private_p2p`, on by default in FLARE and effective in secure mode, which SwarmMed's kits use). **SwarmMed switches it off** unless `SWARMMEDHUB_PRIVATE_P2P` is set. By default, model updates are protected only by per-hop TLS, which the relay terminates, so the coordinating host can read them.
* **Governance and provisioning are centralised.** A lead institution creates the project, runs provisioning and hands the startup package to the other sites. The credentials do not reflect that asymmetry: every site imports every participant's private key, the server's private key and, for each site, a `project_admin` identity that may submit jobs to every site.

SwarmMed offers decentralised computation and aggregation within a coordinated consortium. It is not a leaderless network.

## :material-tag-outline: Version dependency { #version-dependency }

SwarmMedHub pins `nvflare==2.7.1` in `pyproject.toml` and uses it for provisioning, job construction and the admin API. By default SwarmMed builds a runtime image for each network with the same version.

You can use your own runtime image with `SWARMMEDHUB_FLARE_IMAGE`, together with `SWARMMEDHUB_FORCE_CONFIGURED_IMAGE=true` ([NVFlare version](runtime-backend.md#nvflare-version)). The image must contain a compatible FLARE build. SwarmMed does not check this.

## :material-swap-horizontal: Backend portability { #backend-portability }

SwarmMed has no abstract runtime interface. FLARE-specific code sits in provisioning, startup-package handling, container start-up, job construction and control, monitoring, results collection and the training-script adapter. FLARE's job identifiers are stored in the data model. [Runtime backend](runtime-backend.md) maps these dependencies and describes what a port to another runtime such as Flower would involve. No port has been attempted.

## :material-help-circle-outline: When to use FLARE alone { #when-to-use-flare-alone }

If your team is comfortable writing FLARE job configurations, provisioning projects, distributing startup kits and operating containers at each site, FLARE alone is sufficient. SwarmMed would add a layer you do not need.

SwarmMed is worth the extra layer when:

* the people running the study are clinicians and data stewards rather than distributed-systems engineers
* a site's contribution must be auditable and repeatable
* each site needs to validate and inspect its own data before contributing it
* the same infrastructure hosts more than one study

### Limitations

* A participating site must start in client-only mode, which you set through environment variables, not the web interface.
* A monitoring task runs every minute, one pass at a time, in one worker slot. Each pass opens a blocking admin session to every network that is provisioned, starting or running, one after another. As networks accumulate, passes take longer and job status updates lag. That limits how many studies one installation can host at once ([Scalability benchmark](scalability-benchmark.md)).
