---
icon: material/engine
title: Runtime backend
description: Where SwarmMed depends on NVIDIA FLARE, which parts do not, and what moving to another runtime such as Flower would involve.
---

# Runtime backend

This page is for developers who want to know how tightly SwarmMed is bound to NVIDIA FLARE (NVFlare). It maps the FLARE-specific code, lists the parts that do not depend on it, and outlines what a port to another runtime such as Flower would involve. For what FLARE provides and what SwarmMed adds, see [SwarmMed and NVIDIA FLARE](swarmmed-and-nvidia-flare.md).

SwarmMed is built on NVFlare and has **no runtime-abstraction layer**. There is no interface, abstract base class or plug-in point behind which another runtime could be added. The name `DecentralizedRuntimeEngine` does not occur in the code or its history. Code that calls NVFlare's tools and APIs, or depends on its file layout (startup kits, the `prod_00` directory, job workspaces) and its log messages, sits in 16 modules of the `network`, `training`, `results`, `home` and `logs` apps. NVFlare's job identifiers are stored in the data model.

**No port has been attempted.** The sizes on this page are line counts of the code that would change, not a measured effort.

!!! note "The code has grown since this count"
    The counts on this page were made at commit `f3a96fae`, shortly before release 1.0.0. At that point about 5,200 of the 24,502 lines of Python under `apps/` (tests and migrations excluded) depended on NVFlare. At release 1.0.6 `apps/` has 33,698 lines. Releases 1.0.3 to 1.0.5 added modules that also depend on NVFlare's file layout or APIs: server failover (`apps/network/failover.py`), resuming a run (`apps/training/resume.py`, `apps/training/swarmmed_resume.py`) and startup-package fingerprints (`apps/network/fingerprint.py`). The FLARE-specific part is therefore larger today than 16 modules and about 5,200 lines. It has not been recounted.

## :material-link-variant: Where SwarmMed depends on NVFlare { #where-swarmmed-depends-on-nvflare }

| Area | Modules | What is NVFlare-specific | Size at the count |
|---|---|---|---|
| **Provisioning and PKI** | `apps/network/provision.py` (`generate_flare_startup_kit`), `apps/network/master_template.yml` | Writes an NVFlare `project.yml` (a server, and per site a client and a `project_admin` identity) and runs `nvflare provision`. Expects kits under `workspace/<project>/prod_00/<participant>/startup` and adds SwarmMed's files (`.all_participants.json`, `server_host.txt`, `server_aliases.txt`). Rewrites site names to NVFlare's naming rule. Since 1.0.5, re-signs each kit's `startup` folder with `nvflare.lighter.utils.sign_folders` and the root CA key from `state/cert.json`. If that fails, provisioning only logs a warning. | 443 lines, plus a 2,022-line template copied from NVFlare Lighter |
| **Startup packages** | `apps/network/utils.py` (`create_startup_kits_zip`), `apps/network/services.py` (`import_network`) | Export packs each site's kit with an admin kit and a copy of the server kit. Import rebuilds the `prod_00` layout, renames admin kits to `admin-<site>@nvidia.com`, and recovers the server address from `server_host.txt`, `project.yml` or `fed_client.json`. | 530 lines |
| **Container start-up** | `apps/network/tasks.py` (`start_swarm_network_task`, `run_nvflare_preflight_check`, kit discovery) | Finds kits by `fed_server.json` or `fed_client.json`. Starts containers with the kit's `sub_start.sh`. Removes `pid.fl` markers. Publishes the server ports from `fed_server.json`. Keeps NVFlare's job store (`/tmp/nvflare`) inside the server container. Sets `NVFLARE_START_METHOD=spawn`. Runs `nvflare.tool.preflight_check`. | about 920 of 2,224 lines |
| **Job construction** | `apps/training/services.py` (`submit_training_job`) | Builds the job with NVFlare's Job API (`FedJob`): `SwarmServerController`, `SwarmClientController`, `InTimeAccumulateWeightedAggregator`, `PTFileModelPersistor` or `NPModelPersistor`, `SimpleIntimeModelSelector`, and a Client API executor running `custom/training.py`. | 502 lines |
| **Training-script contract** | `apps/training/flare_adapter.py`, `examples/*/training.py`, `experiments/duke_mst_cli/training.py` | The adapter's `init_flare`, `receive_model` and `send_model` wrap `nvflare.client` (also exported as `init`, `receive` and `send`), and it re-exports NVFlare's own `is_running`. `send_model` packs weights into an `FLModel`. The example scripts use the adapter. The breast MRI example also hands its Lightning trainer to NVFlare's `patch`, and the worked example's script imports `nvflare.client.lightning` directly. | 80 adapter lines, nine scripts (1,482 lines) |
| **Job control** | `apps/training/runtime.py`, `apps/training/services.py` (`sync_job_from_nvflare_status`, `stop_training_job`) | Opens admin sessions (`nvflare.fuel.flare_api.Session`) with an admin kit, probes hosts and ports, and patches gRPC to override the TLS server name. Sends `submit_job`, `list_jobs`, `list_clients` and `abort_job` and parses the replies. | 773 lines |
| **Monitoring and site status** | `apps/training/tasks.py` (`monitor_training_jobs`), `apps/training/utils.py`, `apps/training/runtime.py`, `apps/network/runtime.py`, `apps/home/views.py`, `apps/logs/views.py` | Reads round progress and final state from NVFlare log messages (`action=finished_learn_task`, `ending workflow`, `received failure report from client`) in job logs and `docker logs`. Reads the round count from `config_fed_server.json`. Decides whether a site has joined from the server's connection and heartbeat messages. Finds containers through the `compose.yaml` from NVFlare's Docker builder. | 1,241 lines in six modules |
| **Result collection** | `apps/results/tasks.py`, `apps/results/artifacts.py`, parts of `apps/training/services.py` and `apps/training/tasks.py` | Finds artefacts in NVFlare's job workspace, recognises result folders by NVFlare's file names (`log_fl.txt`, `fl_app.txt`, `meta.json`) and the global model by `FL_global_model.pt`, and uploads them to `<project>/results/<job id>/<participant>/`. | 269 lines |
| **Job identity** | `apps/training/models.py`, `apps/results/models.py`, `apps/network/models.py`, `apps/training/utils.py` (`extract_flare_job_uuid`) | Jobs are identified by NVFlare's job ID and UUID (`flare_job_id`, `flare_job_uuid`). Participant IDs are FLARE participant names. Result keys contain the job UUID. | 160 lines in 12 modules |
| **Web interface and CLI** | `apps/network/views.py`, `apps/training/views.py`, network templates, `swarmed_cli/main.py` | Startup-package screens and `swarmed network export-package`. Training pages show NVFlare job IDs and log lines. Since the count, also `swarmed network failover`, `training checkpoints` and `training resume`. | about 400 lines at the count |

`apps/training/views.py` also contains 311 lines of unused copies of, or wrappers around, helpers in `apps/training/runtime.py`. A port would delete them. A later NVFlare release that changes any of these APIs, file layouts or log messages affects the same places.

## :material-link-variant-off: What does not depend on the runtime { #what-does-not-depend-on-the-runtime }

These parts do not use NVFlare's APIs, files or logs:

* **Projects, membership and roles:** `apps/project`.
* **Users and two-factor authentication:** `apps/users`.
* **Data import, object storage and data delivery:** `apps/data`, including the manifest endpoint that training containers call. Its client, `FlareDataFileSystem` in `flare_adapter.py`, uses only HTTP and environment variables despite its name. Mounting a site's data directory read-only is a plain Docker option.
* **Validation sandbox:** `apps/data/sandbox.py` and the results visualisation task.
* **Audit and application logs:** `apps/logs`, apart from the live training-log panel.
* **Backup and messaging:** `apps/backup` and `apps/communication`.
* **Results browsing once artefacts are stored:** `apps/results` works on object-store keys, whatever wrote them. It depends on NVFlare only through the job-identity helpers and global-model file names.
* **Container handling:** about 1,300 lines of `apps/network/tasks.py` (Docker networks, image builds, port checks, container status, stop and clean-up).
* **Status exchange between Hubs:** the authenticated HTTPS messages between sites are SwarmMed's own. Only the status values they carry come from NVFlare.
* **Command line:** `swarmed_cli` calls the same services as the web interface and inherits their dependencies. Apart from `network export-package`, and since releases 1.0.3 to 1.0.6 `network failover`, `training checkpoints` and `training resume`, which work on the FL server's address and FLARE job IDs, it contains nothing FLARE-specific.

## :material-flower-outline: What a port to Flower would involve { #what-a-port-to-flower-would-involve }

This section uses [Flower](https://flower.ai/) 1.39 as the example target. See [Sources](#sources).

### Design changes

1. **Flower has no equivalent of the swarm workflow.** Flower uses a hub-and-spoke architecture. SuperNodes (the sites) talk to a SuperLink, and the strategy, including aggregation, runs in a ServerApp. A port would either aggregate in a ServerApp at the coordinating site, which changes what SwarmMed can claim (see [What "fully decentralised" means here](swarmmed-and-nvidia-flare.md#what-fully-decentralised-means-here)), or build client-side aggregation on top of Flower's messages, with every update still passing through the SuperLink.
2. **Credentials and deployment work differently.** NVFlare gives each participant an X.509 certificate in a startup kit, with admin identities for job submission. A self-hosted Flower deployment runs a long-lived SuperLink at the coordinating site and a SuperNode at each site (`flower-supernode --superlink <address>`, site settings in `--node-config`). TLS is server-authenticated only (`--ssl-ca-certfile`, `--ssl-certfile`, `--ssl-keyfile` on the SuperLink, `--root-certificates` on SuperNodes). SuperNodes authenticate with elliptic-curve key pairs registered with the SuperLink (`flwr supernode register`, `--enable-supernode-auth`). Runs are managed with `flwr run`, `flwr ls`, `flwr stop` and `flwr log`. There are no startup kits, so the startup-package workflow would be redesigned, not translated.
3. **Training scripts must be adapted.** NVFlare's Client API lets a script run its own loop (`while flare.is_running(): flare.receive() … flare.send()`). A Flower ClientApp is a function called once per message (`@app.train()`, taking a `Message` and a `Context` and returning weights as an `ArrayRecord` and metrics as a `MetricRecord`). Loop-style scripts would be restructured or wrapped in a shim, which SwarmMed does not have. Scripts that use NVFlare's Lightning `patch` would need another way to exchange weights.

### Code to replace

| Area | In a Flower port |
|---|---|
| Provisioning and startup packages | Create a CA and the SuperLink certificate. Collect and register each site's SuperNode public key. Ship a package with the CA certificate and SuperLink address. |
| Container start-up | Run `flower-superlink` and `flower-supernode` instead of the kits' start scripts. Replace kit discovery, port handling and the preflight check. Keep the Docker handling. |
| Job construction | A Flower app (a ServerApp with a strategy and a ClientApp around the training script), submitted with `flwr run`. |
| Training adapter and scripts | A new wrapper around the ClientApp interface. Each script's training loop restructured. |
| Job control | `flwr ls`, `flwr stop` and `flwr log`. Admin-kit sessions, host probing and the gRPC patch are dropped. |
| Monitoring and site status | A new status source (run status from the SuperLink, metrics from the app). Every log pattern rewritten. |
| Result collection | Collect the model from wherever the Flower app saves it. Everything downstream of the object store is unchanged. |
| Job identity | Flower run IDs are integers, not UUIDs. The two fields, the UUID parser and the result-key prefix change, with a schema migration. |
| Web interface and CLI | Rename the startup-package screens and command. Status views follow the monitoring rewrite. |

## :material-tag-outline: NVFlare version { #nvflare-version }

SwarmMedHub, meaning the Django and Celery processes that provision networks, build jobs and use the admin API, pins `nvflare==2.7.1` (`pyproject.toml`, `uv.lock`). The FL server and clients run in runtime containers and use whichever FLARE build the runtime image contains. A Hub starts all its server and client containers from one image (`start_swarm_network_task` in `apps/network/tasks.py`).

* **Default:** SwarmMed builds an image for each network from `python:3.12-slim` and the project's runtime requirements, which always include `nvflare==2.7.1` (`_build_local_fallback_image`, with the list from `collect_project_runtime_requirements` in `apps/common/utils.py`). The code first looks for a Dockerfile in `prod_00/nvflare/`, but NVFlare 2.7.1 writes it to `prod_00/nvflare_compose/`, so the build from `python:3.12-slim` is the one that runs.
* **Your own image:** set `SWARMMEDHUB_FLARE_IMAGE` together with `SWARMMEDHUB_FORCE_CONFIGURED_IMAGE=true`. Without the second variable the image is always rebuilt, because the check for project-specific requirements (`_has_custom_runtime_requirements`) counts SwarmMed's own baseline packages, such as `torch`, as project requirements. Nothing is installed from the project's `requirements.txt` into a configured image.

!!! warning
    SwarmMed does not check which FLARE build a configured image contains. The startup kits and job definition are always produced by FLARE 2.7.1 on the Hub. Make sure the image's FLARE build is compatible.

The [breast MRI worked example](breast-mri-worked-example.md) uses such an image. Its FLARE is MediSwarm's fork, distributed as `nvflare_mediswarm` 2.7.2.dev260427. The import name is still `nvflare`, so the kits' start scripts and the training code load the fork, and `nvflare.__version__` reports `0+unknown`. To check the build in an image, run:

```bash
docker run --rm --entrypoint sh <image> -c 'pip list 2>/dev/null | grep -i flare'
```

How the fork differs from 2.7.1 is described in [SwarmMed and NVIDIA FLARE](swarmmed-and-nvidia-flare.md#version-dependency).

## :material-bookmark-outline: Sources { #sources }

Flower documentation, version 1.39, consulted in October 2026:

* [Flower architecture](https://flower.ai/docs/framework/explanation-flower-architecture.html)
* [Run Flower with the Deployment Runtime](https://flower.ai/docs/framework/how-to-run-flower-with-deployment-engine.html)
* [Enable TLS connections](https://flower.ai/docs/framework/how-to-enable-tls-connections.html)
* [Authenticate SuperNodes](https://flower.ai/docs/framework/how-to-authenticate-supernodes.html)
* [Flower CLI reference](https://flower.ai/docs/framework/ref-api-cli.html)
* [Quickstart PyTorch](https://flower.ai/docs/framework/tutorial-quickstart-pytorch.html)
* [`flwr.app.Context`](https://flower.ai/docs/framework/ref-api/flwr.app.Context.html)
