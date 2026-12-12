---
icon: material/hospital-building
title: Deployment across three hospitals
description: Report on installing SwarmMed at three ODELIA hospitals and training an ECG model and the breast-MRI example across their networks, with the problems found and what remains untested.
---

# Deployment across three hospitals

In November 2026 the SwarmMed team installed SwarmMed at three hospitals of the
ODELIA consortium, each on its own institutional network. The team then trained
an ECG model and the breast-MRI worked example across the three hospitals. No
hospital used its own patients' data. Public datasets were copied to their
servers instead. This report covers the set-up, the runs and their results, the
problems found, and what remains untested. Read it if you plan a multi-site
deployment.

!!! info "What this deployment shows"
    SwarmMed's installation, provisioning, training and checkpoint resume work
    across separate hospital networks. The deployment did not test the hospitals'
    own data, data curation, approvals, operation by hospital staff or the web
    interface at the sites (see [Not tested](#not-tested)).

## :material-cog-outline: Set-up { #set-up }

| | Coordinating site | Each hospital |
|---|---|---|
| SwarmMedHub mode | server-only (`SWARMMEDHUB_SERVER_ONLY_MODE`) | client-only (`SWARMMEDHUB_CLIENT_ONLY_MODE`, `SWARMMEDHUB_LOCAL_PARTICIPANT=<site>`) |
| Role | runs the NVIDIA FLARE server, which relays every training message | runs one FL client, which connects outbound to the server's training port (8002). The Hub connects to the administration port (8003) |
| Inbound ports | 8002 and 8003, at the site's address in the consortium VPN | none |
| Installation | on the team's own host, in a privileged container limited to 8 CPUs and 12 GB of memory | on an existing Linux server, in one added privileged container with its own Docker Engine, limited to 16 CPUs and 28 GB of memory |

* **Network layer.** The consortium's existing OpenVPN, not NetBird or Tailscale.
  The team created the network with the CLI, with the server's VPN address and
  the three participants given explicitly. The server's VPN address was listed in
  `SWARMMEDHUB_LOCAL_ADDRESSES` on the coordinating Hub, so that the Hub
  recognized itself as the server ([Networking](networking.md)).
* **Startup package.** Exported at the coordinating site and imported at each
  hospital with `swarmed network import`. It holds every participant's keys and a
  shared administrator identity ([Threat model](threat-model.md)).
* **Installation and operation.** The team installed the three hospital
  instances remotely, over shell access granted by each hospital. It used the
  README's `make` targets plus a configuration override for client-only mode,
  the training runtime and, for ECG, CPU-only training. The instances were
  operated with the CLI. The web interface was not used at the hospitals.
* **Software.** The code that became release
  [v1.0.3](https://github.com/KatherLab/SwarmMed/releases/tag/v1.0.3)
  (doi:[10.5281/zenodo.24291768](https://doi.org/10.5281/zenodo.24291768)),
  with NVIDIA FLARE 2.7.1 and PyTorch 2.10.0. The MRI runs also used the
  data-loader cap described below, published in release
  [v1.0.4](https://github.com/KatherLab/SwarmMed/releases/tag/v1.0.4)
  (doi:[10.5281/zenodo.24369603](https://doi.org/10.5281/zenodo.24369603)).

## :material-heart-pulse: ECG runs (16 November 2026) { #ecg-runs-16-november-2026 }

The [`ecg_ptbxl` template](https://github.com/KatherLab/SwarmMed/blob/v1.0.3/examples/ecg_ptbxl/README.md)
classifies 10-s, 12-lead ECGs from PTB-XL 1.0.3 as normal or abnormal.
PTB-XL's recording sites 0, 1 and 2 went to one hospital each (7,691, 5,038 and
3,318 training records). The remaining recording sites formed a hold-out share
that no hospital trained on. The model is a one-dimensional convolutional network
with 79,169 parameters. It trained for 20 rounds of one local epoch each, on CPUs
only.

* Three runs, with seeds 0, 1 and 2. Each took about 2 min 50 s from start to end
  of the swarm workflow. A round took about 8 s.
* In every round, the updates of all three hospitals were aggregated. In each run,
  all three hospitals ended with the same final model (identical checksums).
* Pooled AUROC 0.928 ± 0.005.
* Each hospital ran the template's evaluation and explanation scripts outside
  SwarmMedHub. The explanation bundles were imported into the coordinating Hub
  for blinded review ([Explainability](explainability.md)).

## :material-image-outline: Breast-MRI runs (17 and 18 November 2026) { #breast-mri-runs-17-and-18-november-2026 }

The team ran the three-node job of the
[worked example](breast-mri-worked-example.md) with one node per hospital: node A
(260 patients) at hospital 1, node B (195) at hospital 2 and node C (65) at
hospital 3. The nodes' data were rebuilt from the split files in
`examples/breast_mri/data_splits`. Model, container image, settings and training
script were those of the simulated runs, except for the data-loader cap described
below. Training ran on each hospital's NVIDIA GPU (RTX A6000 48 GB, RTX A6000
48 GB, RTX 4090 24 GB). The GPU was passed through into the added container, with
the NVIDIA Container Toolkit installed inside that container.

* **Data checks.** At each hospital, the example's validation and visualization
  scripts ran in the Hub's sandbox on the data registered there. All 13 checks
  passed at every site, and each site produced the four summary plots.
* **Three completed 20-round runs.** Each took 2 h 28 min to 2 h 48 min from
  submission to completion, with a median round time of 7.4 to 7.6 min. In the
  third run the FL server received 8.21 GB and sent 8.00 GB
  ([Scalability benchmark](scalability-benchmark.md)). In each run all three
  hospitals ended with the same final model.
* **AUROC.** 0.883 ± 0.013 on the internal Duke test set and 0.801 ± 0.017 on the
  pooled external ODELIA test set (mean ± SD over three runs). The simulated swarm
  runs reached 0.886 ± 0.013 and 0.808 ± 0.029. The models were scored at the
  team's own institution, not at the sites.
* **Explanations.** Grad-CAM, Grad-CAM++ and occlusion maps for eight validation
  breasts per hospital ran at each hospital, outside the Hub's sandbox, and were
  imported into the coordinating Hub. They were not reviewed clinically.
* **Site dropout and resume.** In a further run the team stopped hospital 3's
  client after round 4. The run stalled until the team stopped it. It was then
  resumed from the newest checkpoint with `swarmed training resume` and completed
  (internal AUROC 0.874, pooled external 0.763). The resume needed two NVIDIA
  FLARE timeouts raised beyond the settings of v1.0.3
  ([Server failover](server-failover.md#resuming-over-a-slow-link)).

## :material-alert-outline: Problems found, and where they stand { #problems-found-and-where-they-stand }

| Problem | What happened | Status |
|---|---|---|
| Server settings left in the site kits | The then-unreleased standby-server feature left the server's local settings in each site's NVIDIA FLARE workspace, so clients used the server's internal network settings | Fixed in v1.0.3 |
| Docker address pools overlapping the VPN | Docker's default address pools overlapped the VPN's range, so VPN traffic was routed into a local Docker network | Configuration: move `default-address-pools` ([Troubleshooting](troubleshooting.md#networking)) |
| Permission errors starting the FL client | The task worker was run as root at the hospitals. The sandbox then needed it switched back to the normal user for the data checks | Worker no longer needs root since v1.0.6 ([Troubleshooting](troubleshooting.md#site-scripts-validation-visualization-explanations)) |
| Results not listed after the first ECG run | The coordinating Hub held the job record but no model. The hospitals held the model but no job record | Cause not determined. Models were evaluated outside SwarmMedHub |
| Status messages between Hubs | Need inbound HTTPS on port 5085, which the hospitals did not allow, so participants were shown as offline | Expected in client-only deployments. Registration is read from the FL server log |
| FL container after `docker restart` | A stale process-ID file stops NVIDIA FLARE from starting | Restart through `swarmed network stop` / `start` |
| Placeholder host path | A placeholder left by the setup script's default answers had to be corrected | Installation defect. `make env` now stops on placeholders |
| Out of memory at hospital 1 (first MRI attempt) | The training image started one data-loader worker per logical CPU (36) inside a 16-CPU, 28 GB container | Workers capped at 16 in the MRI training script since v1.0.4 |
| Resume over a slow link | Deploying the 94 MB checkpoint exceeded `admin_timeout` and `start_task_timeout` (10 s each) | Settable since v1.0.4: `SWARMMEDHUB_FLARE_ADMIN_TIMEOUT`, `SWARMMEDHUB_SWARM_START_TASK_TIMEOUT` |

## :material-help-circle-outline: Not tested { #not-tested }

The deployment did not test:

* the hospitals' own data, and with them Stage 1 and the curation of hospital data in Stage 3
* clinical review of the explanations
* evaluation of the MRI models at the sites
* operation by hospital staff, and the web interface at the sites
* a standard installation directly on a hospital server, without an added container
* building the network's own training image
* more than three hospitals
* network interruptions
* recovery from a site dropout without manual steps
* resuming without the dropped site or with added sites
* NetBird as the network layer, or a network layer managed by a hospital
* failure of the coordinating server

Server recovery was tested separately on two laboratory machines (see
[Server failover](server-failover.md)).
