---
icon: material/microscope
title: Breast MRI worked example
description: Report on a three-site swarm that trains a breast MRI classifier on the Duke cohort, with data, software, settings, step-by-step reproduction, results and limitations.
---

# Breast MRI worked example

This report describes a validation study in which SwarmMed trains a breast MRI
classifier as a swarm of three sites. It is for researchers who want to check or
repeat the runs, and for anyone planning a similar imaging study. It lists the
data, software and settings, gives the commands to reproduce the runs, and
summarizes the results and limitations.

The three sites, node_A, node_B and node_C, each hold a disjoint, patient-level
share of the Duke breast MRI cohort. The final model is scored on the Duke test
split and on the test splits of six ODELIA cohorts: CAM, MHA, RUMC, UKA and UMCU,
pooled as the external test set, and RSH, reported on its own. User names,
addresses and paths in the commands are examples.

## :material-database-outline: Data { #data }

| Data | Source | Use |
|---|---|---|
| Duke breast MRI cohort | [The Cancer Imaging Archive (TCIA)](https://doi.org/10.7937/TCIA.e3sv-re93), under its terms of use | training, validation and internal test |
| ODELIA cohorts CAM, MHA, RUMC, UKA, UMCU and RSH | test splits of the ODELIA Challenge 2025 cohorts, on request from the ODELIA consortium | external test only |

SwarmMed does not distribute images. Obtain them from their providers. The
patient-level split and annotation files that define the three sites and the
Duke test set are in
[`examples/breast_mri/data_splits/`](https://github.com/KatherLab/SwarmMed/tree/main/examples/breast_mri/data_splits)
(`node_A`, `node_B`, `node_C`, `node_all` and `test`).

### Layout at each site

SwarmMed mounts `DATA_DIR` read-only into the client container at `/data`.
MediSwarm's loader reads the site's folder there:

```text
<DATA_DIR>/                      e.g. /mnt/data/DUKE_iid
└── node_A/                      the site name (INSTITUTION, or SITE_NAME)
    ├── data_unilateral/
    │   ├── Breast_MRI_001_left/Sub_1.nii.gz
    │   ├── Breast_MRI_001_right/Sub_1.nii.gz
    │   └── ...
    └── metadata_unilateral/
        ├── annotation.csv       UID, PatientID, Lesion, ...
        └── split.csv            UID, Split, Fold
```

* Each sample is one breast. The UID is `<patient>_left` or `<patient>_right`.
  The loader reads only `Sub_1.nii.gz` from each folder, and the model makes one
  prediction per breast. The statistics scripts call these samples exams.
* `Lesion` is 0 (no lesion), 1 (benign) or 2 (malignant). The model has three
  outputs. Scoring takes class 2 as positive and classes 0 and 1 as negative. The
  Duke folders contain only classes 0 and 2.
* Only rows with `Fold` 0 are used. A site's `split.csv` has `train` and `val`
  rows. The Duke test split is a fourth folder, `test`, with `test` rows, used
  only for scoring. The ODELIA cohorts have the same layout, one folder per
  cohort.

### Partition

The partition is by patient and balanced by label. No patient appears in two of
the four folders, or in both the training and the validation split of a site.
The malignant fraction lies between 0.519 and 0.538 in every split.

| Folder | Patients (train / val) | Breasts (train / val) | Malignant fraction (train / val) |
|---|---|---|---|
| `node_A` | 260 (208 / 52) | 520 (416 / 104) | 0.522 / 0.519 |
| `node_B` | 195 (156 / 39) | 390 (312 / 78) | 0.519 / 0.526 |
| `node_C` | 65 (52 / 13) | 130 (104 / 26) | 0.519 / 0.538 |
| `test` | 131 | 262 | 0.523 |
| Total | 651 | 1,302 | |

### Test splits

| Test split | Breasts | Patients | Malignant |
|---|---|---|---|
| Duke | 262 | 131 | 137 |
| CAM | 102 | 51 | 20 |
| MHA | 40 | 20 | 11 |
| RUMC | 14 | 7 | 6 |
| UKA | 40 | 20 | 4 |
| UMCU | 64 | 32 | 5 |
| ODELIA external, the five above pooled | 260 | 130 | 46 |
| RSH | 40 | 20 | 13 |

The ODELIA test splits other than RUMC's also contain benign lesions (class 1),
which count as negative.

### Data checks

[`examples/breast_mri/`](https://github.com/KatherLab/SwarmMed/tree/main/examples/breast_mri)
holds the site scripts that check a site's folder before it joins and plot it.
SwarmMedHub runs them in its script sandbox on the data imported into the site's
Hub, not on `DATA_DIR`.

* `val.py` checks that `annotation.csv` and `split.csv` can be read and have the
  required columns, the cohort size and class balance, that `Lesion` is 0, 1 or 2,
  that every UID is unique and ends in `_left` or `_right`, that every breast is
  in exactly one split, and that no patient is in more than one split. For the
  first 40 breasts in `annotation.csv` it also checks that the breast's folder
  holds `Pre.nii.gz` and `Post_1.nii.gz`.
* `viz.py` saves four plots: class balance by split, exams per patient, age
  distribution by class and split composition.

Training reads only `Sub_1.nii.gz`, so a folder prepared for training alone fails
the file check. Add the pre-contrast and first post-contrast series for at least
the first 40 breasts. The other checks need only the two CSV files.

The project code in `experiments/duke_mst_cli/` contains no site scripts. To run
the checks, copy the code to a folder inside the repository, add the scripts
under the names the Hub expects, update the site's project and import the site's
folder (SWARMED as defined in [step 2](#2-create-the-project-and-the-network-coordinating-host)):

```bash
mkdir -p tmp/duke_code && cp experiments/duke_mst_cli/*.py experiments/duke_mst_cli/requirements.txt tmp/duke_code/
cp examples/breast_mri/val.py tmp/duke_code/validation.py
cp examples/breast_mri/viz.py tmp/duke_code/visualization.py
$SWARMED project update --user <site-user> <SITE_PROJECT> --code-dir tmp/duke_code
$SWARMED data import --user <site-user> --project <SITE_PROJECT> tmp/node_A
$SWARMED data validate --user <site-user> --project <SITE_PROJECT> --wait
$SWARMED data visualize --user <site-user> --project <SITE_PROJECT> --wait
```

`tmp/node_A` stands for a copy of the site folder, or of its
`metadata_unilateral/` and the image folders the file check opens. The scripts
find the two folders anywhere in the imported data. All checks passed on the
`node_A`, `node_B`, `node_C` and `test` folders, and again at each site of the
[deployment across three hospitals](deployment-across-three-hospitals.md).

## :material-package-variant-closed: Software { #software }

| Component | Version |
|---|---|
| Runtime image (FL server and clients) | MediSwarm runtime image `jefftud/odelia@sha256:35b600ea5b8aab58f5c2fa5a59e29e1aed864cc301a2f3b4a2b286aeb4858aa6`, tag `1.4.3-dev.260427.ab6397b`, linux/amd64. Tagged locally as `odelia:paper-apr2026` |
| NVFlare in the runtime image | `nvflare_mediswarm 2.7.2.dev260427`, MediSwarm's fork of NVFlare: branch `MediSwarm-2.7.2` at commit `17f28b28eb9a80381251c3a325f7dc51f95d52c6` (15 April 2026), built into the image on 27 April 2026. `nvflare.__version__` reports `0+unknown` |
| Training stack in the runtime image | Python 3.10.14, PyTorch 2.2.2 with CUDA 12.1, PyTorch Lightning 2.4.0. MediSwarm's model and data code in `/MediSwarm/application/jobs/_shared/custom` |
| SwarmMed (Hub and `swarmed` CLI) | this repository. It pins `nvflare==2.7.1`, which the Hub uses to provision the startup kits, build the job and submit it |
| Scoring image | `jefftud/odelia@sha256:a58e982e4f5abeb7731816a96a6c553eb97097e4fa626db5175a4a72b81df21c`, tag `1.0.2` |

Both images were listed on Docker Hub under these digests on 9 October 2026.

!!! warning "Training hosts need internet access"
    The MST model loads its backbone, DINOv2 ViT-S/14, through `torch.hub` when
    it is built. Each client container downloads the code from the `main` branch
    of `github.com/facebookresearch/dinov2` and the pretrained weights from
    `dl.fbaipublicfiles.com` at the start of training. This code is not pinned by
    the image digest.

## :material-tune-variant: Training code and settings { #training-code-and-settings }

The project's code is in
[`experiments/duke_mst_cli/`](https://github.com/KatherLab/SwarmMed/tree/main/experiments/duke_mst_cli):

| Script | Purpose |
|---|---|
| `training.py` | the swarm client |
| `train_local_baseline.sh` | single-site and centralized baselines (see [Baselines](#baselines)) |
| `export_global_predictions.py` | scoring with per-case output (see [Evaluation](#evaluation)) |
| `evaluate_global_model.py` | the same metrics without the per-case file |
| `build_*.py` | statistics (see [Statistics](#statistics)) |
| `make_scrambled_labels.py` | label permutation for the [negative control](#negative-control) |

`training.py` is a thin NVFlare client. It uses NVFlare's PyTorch Lightning
client API and takes the data pipeline, model and trainer from MediSwarm's
`threedcnn_ptl` module, which comes with the runtime image. The script cannot run
without it. In every round it validates the global model it receives and then
trains it locally. `requirements.txt` lists the job's packages. With the
configured image forced (see below), nothing is installed from it.

The model and training, as defined by MediSwarm's code in the image:

* **Model:** MST, a DINOv2 ViT-S/14 encoder applied to each slice followed by a
  transformer across slices, with three outputs.
* **Loss:** cross-entropy weighted by the inverse class frequencies of the site's
  training split.
* **Optimizer:** AdamW with a learning rate of 1e-6.
* **Batches:** batch size 1 with gradients accumulated over 8 batches, in 16-bit
  mixed precision.
* **Preprocessing:** each volume is cropped or padded to 224 × 224 × 32 voxels and
  intensity-normalized. Training adds a random flip or rotation and random noise.

### Site settings

Set these at each training host:

| Variable | Value | Effect |
|---|---|---|
| `SITE_NAME`, `INSTITUTION` | `node_A`, `node_B` or `node_C` | the site folder read under `DATA_DIR`. Required |
| `DATA_DIR` | host directory that holds the site folder | mounted read-only at `/data` in the client container. Required |
| `SCRATCH_DIR` | writable host directory | the site's Lightning logs and local checkpoints. Required |
| `MODEL_NAME` | `MST` | default in `training.py` |
| `CONFIG` | `unilateral` | one sample per breast. Default |
| `EPOCHS_PER_ROUND` | `5` | base of the epoch rule below. Default |
| `EPOCHS_MAX_CAP` | `10` | cap of the epoch rule. Default |
| `SWARMMEDHUB_MST_EXPORT_PREDICTIONS` | unset (off) | per-round prediction CSVs, much slower than training on these volumes |

`SWARM_ROUNDS = 20` is a constant in `training.py`. The Hub reads it when it
builds the job. `SWARMMEDHUB_SWARM_ROUNDS` in the environment of the process that
submits the job overrides it.

MediSwarm sets each site's local epochs per round from the size of its training
split: round(`EPOCHS_PER_ROUND` × 500 / n), clamped to between 1 and
`EPOCHS_MAX_CAP`. Here n is the number of training samples and 500 is the
default of `EPOCHS_REFERENCE_DATASET_SIZE`. For node_A, node_B and node_C (416,
312 and 104 training samples) this gives 6.0, 8.0 and 24.0, so 6, 8 and 10
epochs per round, as the clients log. Over 20 rounds that is 120, 160 and 200
local epochs.

MediSwarm's code starts one data-loader worker per CPU it is told of.
`training.py` passes the number of CPUs available to the client, capped at
`SWARMMED_MAX_LOADER_WORKERS` (default 16). On hosts with many CPUs, one worker
per CPU can use more memory than a client has
(`experiments/duke_mst_cli/README.md`). The recorded runs predate this cap.
SwarmMed sets no CPU limit on client containers, so on the recorded hosts, with
16 logical CPUs each, they started 16 workers, the same as the cap's default.

### Platform settings

| Variable | Set on | Value | Effect |
|---|---|---|---|
| `SWARMMEDHUB_FLARE_IMAGE` | every host | `odelia:paper-apr2026` | image of the server and client containers |
| `SWARMMEDHUB_FORCE_CONFIGURED_IMAGE` | every host | `true` | use that image. Without it SwarmMed ignores the image whenever the job's runtime requirements list packages beyond its minimal set, as here, and builds its own |
| `SWARMMEDHUB_SERVER_ONLY_MODE` | coordinating host | `true` | start only the FL server from the startup package |
| `SWARMMEDHUB_CLIENT_ONLY_MODE` | training hosts | `true` | start only a client, never a copy of the server |
| `SWARMMEDHUB_LOCAL_PARTICIPANT` | training hosts | `node_A`, `node_B` or `node_C` | which site's client to start |
| `SWARMMEDHUB_FORCE_GPU` | training hosts | `true` | give the client container the GPUs even though `docker info` lists no runtime named `nvidia`, as on the recorded hosts. Otherwise the client starts on the CPU and MediSwarm's model stops with "This example requires a GPU" |

The FL server listens on 8002 (fed-learn) and 8003 (admin) by default. The ports
are written into the startup kits, so set `SWARMMEDHUB_FED_LEARN_PORT` and
`SWARMMEDHUB_ADMIN_PORT` before you create the network if you need other ports.
See [Networking](networking.md).

## :material-history: Recorded runs { #recorded-runs }

Every run trained for 20 rounds, with the FL server on a coordinating host that
did not train and one GPU at each training site.

| Run | Name in the statistics | Date | NVFlare job | `FL_global_model.pt` MD5 |
|---|---|---|---|---|
| Repetition 1 | `swarm_repetition_1` | 28 Apr 2026 | `1a581be8-069f-45d5-9e87-80b78c7e285a` | `7d24179145a3a8cb43e2edf0d065f7cc` |
| Repetition 2 | `swarm_repetition_2` | 28 Apr 2026 | `37bc58d0-9425-4180-9846-7273cd55d2bf` | `172f8bcf98f1fb6199261be8bbdfc9a3` |
| Web-interface run | `hub_poc_run1` | 4 May 2026 | `58179610-4c7f-4ce5-87fd-a6077333bdab` | `599f69ba046074ecf8fda56506679e65` |
| Repetition 3 | `swarm_repetition_3` | 15 Sep 2026 | `f6812656-cafa-4d59-a2a9-4584eef668f3` | `5f4b88e4be79e44833a71759f710c114` |
| Ablation, node_A and node_B only | `swarm_ablation_no_nodeC` | 22 Sep 2026 | `d67d860d-3e48-407a-adb5-0b154c6d1ed6` | `3f8295a4cd2f5de02722cdca72996742` |
| Negative control, permuted labels | `swarm_scrambled_label_control` | 8 Oct 2026 | `2b7fca67-62da-4696-9e7b-8ce9a8d88c69` | `817b31a4583214b59ed8f273fb46421c` |
| FedProx | `swarm_fedprox_mu001` | October 2026 | | `1f110a09e117983ece976ca35106cc08` |

The single-site and centralized baselines, three runs each, were trained in
October 2026 in the same image with the same settings (see
[Baselines](#baselines)).

* **Hosts.** Repetitions 1 and 2 and the web-interface run placed node_A,
  node_B and node_C on training hosts 1, 2 and 3. The later runs swapped node_A
  and node_C (hosts 3, 2 and 1). See
  [Hardware and run measurements](#hardware-and-run-measurements).
* **Ports.** Repetitions 1 and 2 and the web-interface run used the default ports
  8002/8003. Repetition 3 used 8012/8013, and the ablation and the negative
  control 8014/8015, because another FLARE deployment held the defaults on the
  coordinating host.
* **Runtime image.** Repetition 3, the negative control and the FedProx run used
  the image under [Software](#software), pinned by digest. For repetitions 1 and
  2 the image was not recorded at the time. It was identified afterwards from
  build dates as the same build (`1.4.3-dev.260427.ab6397b`, pushed to Docker Hub
  on 27 April 2026). The build before it, `1.4.3-dev.260424.66c7b48`
  (`sha256:f1b49a0c6e2c913ee5180e7a9d5af3e981865f0ec413695c727925ead9ddc9ab`),
  cannot be ruled out. The image of the web-interface run and of the ablation
  was not recorded.
* **Code.** Repetition 3, the web-interface run, the ablation and the negative
  control ran `experiments/duke_mst_cli/training.py` as it was before the
  data-loader worker cap was added. Apart from the cap, only the project id,
  which the Hub writes into the script, differs. The copy kept for repetition 2
  differs in one respect: it always wrote per-round prediction CSVs. The
  coordinating host's copy for repetition 1 was overwritten. Repetitions 2 and 3,
  the web-interface run and the negative control generated a byte-identical
  client job configuration. The ablation's differs only in waiting for two sites
  instead of three.
* **SwarmMed.** The coordinating host ran commit `5b0b8173` for repetition 3.
  The training hosts ran an April 2026 copy of SwarmMed that is not a git
  checkout.
* **FedProx.** The FedProx run used the same three hosts and image, with
  `FEDPROX_MU=0.01` in the clients' runtime environment. This turns on the
  proximal term of MediSwarm's training code (`fedprox_callback.py` in the
  image).
* **Checks.** In repetition 3, the ablation and the negative control, the final
  model had the same MD5 on every site.

## :material-memory: Hardware and run measurements { #hardware-and-run-measurements }

| Host | CPUs | RAM | GPU | Role |
|---|---|---|---|---|
| Training hosts 1 and 2 | 16 logical | 125 GiB | Quadro RTX 6000 (24 GB) | one site each |
| Training host 3 | 16 logical | 125 GiB | Quadro RTX 8000 (48 GB) | one site |
| Coordinating host | 24 logical | 62 GiB | present, not used | SwarmMedHub and the FL server |

All four hosts belong to one institution and were connected over a Tailscale
overlay. Only the coordinating host ran the full platform. Each training host ran
a reduced copy of SwarmMed: its Python environment with PostgreSQL and Redis
containers, without the web application, task worker or object store. The startup
kit was imported into it, and the client container was started from it in
client-only mode. This is how the example was run, not a packaged deployment
mode. Only the client container needs the GPU and the data.

| Measurement | Value |
|---|---|
| Runtime image size | 15.6 GB (5.2 GB to download), needed on every host that runs a FLARE container, the coordinating host included |
| Imaging data on disk | 6.8 GiB at the largest node (520 breasts from 260 patients), 1.8 GiB at the smallest (130 breasts from 65 patients) |
| Scratch directory after the smoke test and the 20-round run | 1.6 GiB at node_A |
| GPU memory in use while training | 2,572–2,710 MiB (2.5–2.6 GiB) per training host |
| GPU utilization while training | 79–94% (one sample read 0%) |
| 20-round run time (repetition 3) | 3 h 01 m wall clock in the FL server log (09:12:48 to 12:14:04 UTC). 3 h 07 m in the Hub's job record, which runs from submission until the Hub registered completion |
| FL server traffic | 9.8 GB in and 9.4 GB out (9.76 GB received and 9.38 GB sent), including the 2-round smoke test and the container's other traffic over the ten days it ran |

* No GPU samples were taken during the 20-round run itself. The GPU figures come
  from `nvidia-smi` samples of the 2-round smoke test, the two-site ablation run
  and a later run of the same configuration. A smoke-test reading of 8,103 MiB on
  node_A's GPU is left out, because an unrelated test deployment was using that
  GPU at the time. When the 20-round run started, that deployment still held
  memory on node_A's GPU but showed 0% utilization. Its activity during the run
  was not recorded.
* The expected traffic from the relay pattern is about 7.7 GB per direction for
  20 rounds with three sites and the 94 MB model, including the distribution of
  the final model, plus about 0.9 GB per direction for the smoke test. See
  [Scalability benchmark](scalability-benchmark.md#what-this-means-for-a-real-study).
* The example has only run on 24 GB and 48 GB cards. The measured GPU memory
  suggests it would fit on a much smaller card.
* MediSwarm's runtime sets both server deadlines (`progress_timeout` and the
  maximum status-report interval) to 360,000 s (100 h) by default.

## :material-replay: Reproduce the runs { #reproduce-the-runs }

The set-up uses four hosts on a Tailscale overlay. The coordinating host runs
SwarmMedHub and the FL server. Each training host holds one site's data and runs
that site's client, which connects out to the server's fed-learn port (see
[Networking](networking.md)). On a host that runs SwarmMedHub, run the `swarmed`
CLI inside the app container, as shown below. The host-side `uv run swarmed` in
the experiment's README cannot reach the database of a standard installation.

### 1. Prepare every host

```bash
docker pull jefftud/odelia@sha256:35b600ea5b8aab58f5c2fa5a59e29e1aed864cc301a2f3b4a2b286aeb4858aa6
docker tag jefftud/odelia@sha256:35b600ea5b8aab58f5c2fa5a59e29e1aed864cc301a2f3b4a2b286aeb4858aa6 \
  odelia:paper-apr2026
```

The coordinating host runs a SwarmMedHub installation (see
[Installation](installation.md)). Each training host needs Docker with NVIDIA GPU
support, its site folder under `DATA_DIR`, and SwarmMed to import the startup
package and start its client.

### 2. Create the project and the network (coordinating host)

```bash
SWARMED="docker exec -w /app swarmmedhub python3 -m swarmed_cli.main"
$SWARMED project create --user <hub-user> --title "DUKE MST IID 3-site" \
  --code-dir ./experiments/duke_mst_cli --json
$SWARMED network create --user <hub-user> --project <PROJECT> --name "DUKE IID 3-site" \
  --server-ip 100.64.0.1 \
  --participant node_A=100.64.0.11 --participant node_B=100.64.0.12 \
  --participant node_C=100.64.0.13 \
  --no-local-client --json
$SWARMED network export-package --user <hub-user> <NETWORK> --out tmp/startup.zip
```

* The app container mounts the repository at `/app`, so `--code-dir` and `--out`
  are paths in the repository.
* `--no-local-client` keeps the coordinating host from being added as a fourth
  training site.
* NVFlare rejects underscores in participant names, so `node_A` becomes `node-A`
  in the kits and the job. `SITE_NAME` keeps the underscore.

!!! warning "Send the startup package securely"
    The package holds every site's kit. Each kit also contains the FL server's
    private key and an admin key. Send it to the sites over a secure channel
    (see [Threat model](threat-model.md)).

### 3. Import the startup package (each training host)

```bash
# SWARMED defined as in step 2
$SWARMED network import --user <site-user> --project <SITE_PROJECT> \
  --name "DUKE IID 3-site" --package tmp/startup.zip --json
```

The imported network keeps the coordinator's network ID. The recorded training
hosts ran SwarmMed outside containers against their own database
(`.venv/bin/swarmed ...` with `DB_HOST=127.0.0.1`) and imported into an existing
project.

### 4. Start the FL server (coordinating host)

`swarmed network start` and the web interface hand the start to the Hub's Celery
worker, which does not see variables given on the command line. Call the start
task directly instead, in a process that has the variables:

```bash
docker exec -w /app \
  -e SWARMMEDHUB_SERVER_ONLY_MODE=true \
  -e SWARMMEDHUB_FLARE_IMAGE=odelia:paper-apr2026 \
  -e SWARMMEDHUB_FORCE_CONFIGURED_IMAGE=true \
  swarmmedhub python3 manage.py shell -c \
  "from network.tasks import start_swarm_network_task; start_swarm_network_task('<NETWORK>', <USER_ID>)"
```

`<USER_ID>` is the numeric id of the Hub user. Alternatively, put the variables
into the Celery worker's environment and start from the CLI or the web interface
(see [Networking](networking.md)). The recorded runs did not use that route.

### 5. Start the clients (each training host)

Run this from the SwarmMed directory, here with the values for node_A:

```bash
export SWARMMEDHUB_CLIENT_ONLY_MODE=true SWARMMEDHUB_LOCAL_PARTICIPANT=node_A
export SWARMMEDHUB_FLARE_IMAGE=odelia:paper-apr2026 SWARMMEDHUB_FORCE_CONFIGURED_IMAGE=true
export SWARMMEDHUB_FORCE_GPU=true
export SITE_NAME=node_A INSTITUTION=node_A
export DATA_DIR=/mnt/data/DUKE_iid SCRATCH_DIR=/mnt/scratch/duke_mst/node_A
export MODEL_NAME=MST CONFIG=unilateral EPOCHS_PER_ROUND=5 EPOCHS_MAX_CAP=10
# Specific to the recorded hosts, which ran SwarmMed outside containers:
export DB_HOST=127.0.0.1 DB_PORT=5432 HOST_PROJECT_PATH=/path/to/SwarmMed
.venv/bin/python manage.py shell -c \
  "from network.tasks import start_swarm_network_task; start_swarm_network_task('<NETWORK>', <USER_ID>)"
```

The client container mounts `DATA_DIR` read-only and `SCRATCH_DIR` read-write.
The site's data is not imported into SwarmMed.

### 6. Train (coordinating host)

Run a 2-round smoke test first, then the full 20 rounds:

```bash
docker exec -w /app -e SWARMMEDHUB_SWARM_ROUNDS=2 swarmmedhub python3 -m swarmed_cli.main \
  training start --user <hub-user> --network <NETWORK> --json        # 2-round smoke test
$SWARMED training start --user <hub-user> --network <NETWORK> --json     # 20 rounds
$SWARMED training watch --user <hub-user> <JOB> --network <NETWORK> --interval 60
```

* `training start` builds and submits the job in the CLI process, so
  `SWARMMEDHUB_SWARM_ROUNDS` applies. The smoke test before repetition 3 took 42
  minutes.
* The Hub submits only while its own record of the network is running. This is
  why the server is started from the Hub that submits.
* The Hub refuses to submit when the project's stored code has no `training.py`,
  for example while object storage is down.

The job uses NVFlare's client-controlled swarm workflow (`SwarmServerController`,
`SwarmClientController`). All three sites train and aggregate. Each round waits
for all three (`min_responses_required: 3`), and `private_p2p` is off. Updates
are averaged with `InTimeAccumulateWeightedAggregator` over full weights. Each
update is weighted by the optimizer steps its site reports for the round, which
NVFlare's Lightning integration takes from `trainer.estimated_stepping_batches`.
With batch size 1, gradients accumulated over 8 batches and 6, 8 and 10 epochs,
node_A, node_B and node_C take 312, 312 and 130 steps per round, so their
weights are 0.41, 0.41 and 0.17 in every round. node_C's weight is above its
0.125 share of the training data because it trains more epochs per round. Models
are stored by `PTFileModelPersistor`, chosen because `training.py` imports
`torch`. The job also configures `SimpleIntimeModelSelector` for a metric named
`accuracy`, which never reaches it. The client logs show
`global best metric is None`, so no best model is selected.

### 7. Collect the model

Each training host ends with the global model after the last round, about 94 MB:

```text
workspaces/<project>/<network>/workspace/<project_name>/prod_00/node-A/<NVFlare job>/app_node-A/FL_global_model.pt
```

`<project>` is the id of the project on that host and `<project_name>` its title
as a slug with underscores (`DUKE MST IID 3-site` becomes
`duke_mst_iid_3_site`). The other hosts have `node-B` and `node-C`. The file is
NVFlare's PyTorch persistor output, a dictionary whose `model` entry is the state
dict. Compare the MD5 across the hosts and copy one file for scoring.

## :material-scale-balance: Baselines { #baselines }

The matched single-site and centralized baselines were trained with
`experiments/duke_mst_cli/train_local_baseline.sh`, three runs per arm, on the
three training hosts. The script runs MediSwarm's `main.py` in local-training
mode (`TRAINING_MODE=local_training`) in the swarm runs' image, pinned by digest,
on one site's folder. It uses the same model, data module and settings as a swarm
client, in one continuous run without NVFlare. The calls for run 1 (paths are
examples):

```bash
B=experiments/duke_mst_cli/train_local_baseline.sh
$B node_A   1 120 /mnt/data/DUKE_iid /mnt/data/matched_baselines
$B node_B   1 160 /mnt/data/DUKE_iid /mnt/data/matched_baselines
$B node_C   1 200 /mnt/data/DUKE_iid /mnt/data/matched_baselines
$B node_all 1  60 /mnt/data/DUKE_iid /mnt/data/matched_baselines
```

* **Single-site (local) models** train for as many epochs as their site trains
  in the 20 swarm rounds (6, 8 and 10 epochs per round at node_A, node_B and
  node_C).
* **The centralized model** trains on `node_all`, the three sites' training and
  validation data pooled (`examples/breast_mri/data_splits/node_all/`), for 60
  epochs. This is the same number of optimizer steps as node_A and node_B take in
  the swarm.
* **The no-collaboration ensemble** of run k is not trained or scored. The
  statistics average, case by case, the scores of the three single-site models
  of run k.

No global random seed is set.

Each run leaves two checkpoints, written as `FL_global_model.pt` files that the
scorer loads like a swarm model. `<name>_last` is the model after the last epoch
and is the one compared with the swarm. `<name>_best` is the checkpoint
MediSwarm's training code selected on the validation set, used as a sensitivity
analysis. `<name>` is `matched_local_<site>_rep<k>` or
`matched_centralised_rep<k>`. Both are scored like the swarm models (see
[Evaluation](#evaluation)), with `--model-family matched_baseline` and output in
`predictions/matched_baseline/<name>/`. The launcher used for the recorded runs
also copied the checkpoints to the scoring host and started the scoring there.
That step is not in the script.

## :material-clipboard-check-outline: Evaluation { #evaluation }

Each checkpoint is scored with
`experiments/duke_mst_cli/export_global_predictions.py` on the test split
(`Split` test, `Fold` 0) of each cohort only. For the three repetitions, the
ablation and the negative control, the script ran in the scoring image on a GPU
host. The recorded call, condensed (paths are examples):

```bash
SCORER=jefftud/odelia@sha256:a58e982e4f5abeb7731816a96a6c553eb97097e4fa626db5175a4a72b81df21c
WORK=/mnt/data/scoring   # scripts/export_global_predictions.py, models/<name>/FL_global_model.pt
DUKE=/mnt/data/DUKE_iid ODELIA=/mnt/data/odelia
score() {  # <name> <cohort> <data root> <folder>
  docker run --rm --gpus all --entrypoint python \
    -e PYTHONPATH=/MediSwarm/application/jobs/ODELIA_ternary_classification/app/custom \
    -v "$WORK":/work -v "$WORK/torch_cache":/root/.cache/torch \
    -v "$DUKE":"$DUKE":ro -v "$ODELIA":"$ODELIA":ro \
    "$SCORER" /work/scripts/export_global_predictions.py \
      --checkpoint "/work/models/$1/FL_global_model.pt" --model-id "$1" --model-family swarm \
      --dataset "$2" --data-root "$3" --institution "$4" --split test \
      --scratch-dir /work/scratch --batch-size 1 --num-workers 2 \
      --output-csv "/work/predictions/swarm/$1/$2.csv" \
      --output-json "/work/predictions/swarm/$1/$2.json"
}
score swarm_repetition_3 DUKE_test "$DUKE" test
for c in CAM MHA RUMC UKA UMCU RSH; do score swarm_repetition_3 "$c" "$ODELIA" "$c"; done
```

`torch_cache` keeps the DINOv2 code that `torch.hub` downloads on first use. For
each cohort the script writes two files:

* `<cohort>.csv`, one row per breast, with the `uid`, `y_true` (1 if `Lesion` is
  2), `y_score` (the model's probability for class 2), `y_pred` (1 if the
  predicted class is 2), the model name and the checkpoint's MD5.
* `<cohort>.json`, with AUROC, accuracy, F1, sensitivity, specificity and the
  confusion matrix, and the checkpoint keys that were ignored, missing or
  unexpected. For every recorded checkpoint only the two class-weight buffers
  (`_class_weight`, `loss.weight`) were ignored, and no key was missing or
  unexpected.

`evaluate_global_model.py` in the same directory computes the same metrics
without the per-case file. The statistics use the per-case files.

## :material-sigma: Statistics { #statistics }

Copy each scored model's directory to
`results/duke_mst_cli/stat_tests/predictions/swarm/<name>/` in the repository,
and the baselines to `predictions/matched_baseline/<name>/`. Then run the scripts
from the repository root with its Python environment. They read and write paths
under `results/`, which git ignores:

```bash
.venv/bin/python experiments/duke_mst_cli/build_delong_report.py
.venv/bin/python experiments/duke_mst_cli/build_results_summary.py
.venv/bin/python experiments/duke_mst_cli/build_nodec_analysis.py
.venv/bin/python experiments/duke_mst_cli/build_scalability_report.py
.venv/bin/python experiments/duke_mst_cli/build_matched_baseline_report.py
```

Paths below are relative to `results/duke_mst_cli/stat_tests/` unless shown in
full.

??? note "`build_delong_report.py`"
    Reads `predictions/swarm/swarm_repetition_{1,2,3}/`, the earlier baseline
    exports in `raw/local_iid/`, and each ODELIA cohort's `annotation.csv` and
    `split.csv` in `metadata/odelia/<cohort>/`. It stops if the baseline exports
    are missing. It writes:

    * `all_predictions.csv`: every model, cohort and breast, with the external
      cohorts restricted to their test split.
    * `pairwise_delong_results.csv`: per cohort, paired DeLong tests of each swarm
      run against each baseline run and against the other swarm runs.
    * `validation_checks.json`: each swarm AUROC recomputed from its CSV, matching
      labels in every pair, and identical cases for every model per cohort.
    * `duke_mst_delong_comparison.xlsx`: per-model metrics, the pairwise tests,
      the model lists, the prediction sources and the checks as a workbook.
    * The normalized baseline predictions in `predictions/local/`.

??? note "`build_results_summary.py`"
    Reads `all_predictions.csv` and, if present, `predictions/swarm/hub_poc_run1/`
    and `predictions/swarm/swarm_scrambled_label_control/`. It writes:

    * `auroc_repetition_summary.csv`: per arm and cohort, the AUROC of each run
      with mean, SD and a 95% t-interval.
    * `noninferiority_tests.csv`: for the Duke and the pooled external test sets,
      swarm minus centralized and swarm minus ensemble, as paired DeLong tests per
      run and a t-interval across runs, judged at margins of 0.03 and 0.05.
    * `ensemble_baseline.csv`: the arms side by side, including the
      no-collaboration ensemble.
    * `gui_vs_cli.csv`: the web-interface run against the spread of the three
      repetitions.
    * `scrambled_label_control.csv` (see [Negative control](#negative-control)),
      `cohort_sizes.csv`, and `results_summary.md` with these tables in readable
      form.

??? note "`build_nodec_analysis.py`"
    Reads `all_predictions.csv` and `predictions/swarm/swarm_ablation_no_nodeC/`.
    It writes `nodec_analysis.md` and `nodec_contribution.png` and `.svg`, which
    compare the three-site swarm with the swarm without node_C, and each site's
    single-site model with the swarm model. The PNG is also in
    `docs/assets/results/`.

??? note "`build_scalability_report.py`"
    Reads `results/scalability/scalability_raw.csv` and writes
    `scalability_summary.md`, `scalability.png` and `scalability.svg` next to it.
    It belongs to the [scalability benchmark](scalability-benchmark.md), not to
    the breast MRI runs. The benchmark script that writes its input is not in the
    repository.

??? note "`build_matched_baseline_report.py`"
    Compares the swarm with the matched baselines (see [Baselines](#baselines))
    and the single runs with the swarm. It reads only per-case predictions:
    `predictions/swarm/swarm_repetition_{1,2,3}/`, the baselines in
    `predictions/matched_baseline/` and, if present, `predictions/swarm/` of
    `swarm_fedprox_mu001`, `swarm_ablation_no_nodeC`, `hub_poc_run1` and
    `swarm_scrambled_label_control`. It writes:

    * `matched_auroc_by_model.csv`: every model's AUROC on every cohort.
    * `matched_arm_summary.csv`: per arm (node_A, node_B, node_C, centralized,
      ensemble and swarm), checkpoint and cohort, the AUROC of each run with mean,
      SD and a 95% t-interval.
    * `matched_comparisons.csv`: the swarm minus the centralized model, the
      ensemble and node_C's model, as a paired DeLong test per run (run k against
      run k) and as the mean of the three differences with a 95% t-interval, with
      the swarm's mean AUROC as a percentage of the reference's.
    * `matched_single_runs.csv`: each single run's AUROC with a DeLong 95%
      interval and a test against 0.5, the 95% prediction interval of the three
      swarm runs for a further run, and paired DeLong tests against each swarm
      run.
    * `matched_report.md` with the main tables in readable form.

The baseline arms of `build_delong_report.py`, `build_results_summary.py` and
`build_nodec_analysis.py` are the earlier baselines described under
[Limitations](#limitations). The comparisons with the matched baselines and the
results of the single runs come from `build_matched_baseline_report.py`.

Re-running the first four scripts on the recorded inputs on 9 October 2026
reproduced the recorded CSV and JSON outputs and both PNG figures byte for byte.

## :material-chart-box-outline: Results { #results }

| Comparison | Runs | Where the result is |
|---|---|---|
| Swarm vs centralized, single-site (local) and ensemble | three swarm repetitions against three runs of each matched baseline arm | `matched_comparisons.csv`, `matched_arm_summary.csv`, `matched_report.md` |
| Web-interface run vs CLI runs | `hub_poc_run1` against the spread of the three repetitions | `gui_vs_cli.csv`, `matched_single_runs.csv` |
| FedProx | `swarm_fedprox_mu001` against the three repetitions | `matched_single_runs.csv` |
| Node C ablation | `swarm_ablation_no_nodeC` against the three-site swarm, and each site's single-site model against the swarm | `matched_single_runs.csv`, `nodec_analysis.md`, `nodec_contribution.png` |
| Negative control | `swarm_scrambled_label_control` against 0.5 and against each repetition | `scrambled_label_control.csv`, `matched_single_runs.csv` |

The three swarm repetitions reached a Duke test AUROC of 0.875, 0.901 and 0.882,
or 0.886 ± 0.013 (mean ± SD). On the pooled external ODELIA test set they reached
0.808 ± 0.029.

![What a site contributes, and what it gains by joining](assets/results/nodec_contribution.png)

The figure comes from `build_nodec_analysis.py`. Its single-site and centralized
reference values are the earlier baselines, not the matched ones (see
[Limitations](#limitations)).

## :material-shuffle-variant: Negative control { #negative-control }

The negative control repeats the swarm with labels that carry no information
about the images. It checks that the pipeline does not leak the test labels and
that the swarm's performance comes from learning.

* For each site, a copy of its folder was made with the images hard-linked and
  `split.csv` copied unchanged.
* The `Lesion` values in `annotation.csv` were randomly permuted within the
  training split and, separately, within the validation split. The seeds were
  20261007, 20261008 and 20261009 for node_A, node_B and node_C.
* Every split keeps its patients and its class balance. The Duke test folder was
  not touched.
* Sites, image, `training.py` and settings were those of repetition 3.

The copies were made with `experiments/duke_mst_cli/make_scrambled_labels.py`.
Run on the same site folders with the same seeds, it reproduces the control's
`annotation.csv` files byte for byte:

```bash
python3 experiments/duke_mst_cli/make_scrambled_labels.py \
  /mnt/data/DUKE_iid/node_A /mnt/data/DUKE_iid_scrambled/node_A 20261007
```

The output folder must be on the same file system as the site folder, because
the images are hard-linked.

The control's model is scored like the swarm runs, against the true labels of the
test splits. `build_results_summary.py` then reports, per cohort and for the
pooled sets, its AUROC with a DeLong 95% interval, a test against 0.5, and paired
DeLong tests against each swarm repetition (`scrambled_label_control.csv`).

## :material-alert-circle-outline: Limitations { #limitations }

* **One public cohort, one institution.** All three sites hold shares of the same
  public Duke cohort, split by patient and balanced by label, on hosts of one
  institution. The runs do not test differences between real hospitals' data or
  networks. For a deployment across separate hospital networks, see
  [Deployment across three hospitals](deployment-across-three-hospitals.md).
* **No global seed.** Neither `training.py` nor MediSwarm's training code sets a
  global random seed. MediSwarm's data module only fixes its data loaders'
  generator, at seed 0. Training also runs in 16-bit mixed precision on GPUs, and
  the three repetitions ended with three different models. Judge a new run
  against the spread of the repetitions, not against any one of them.
* **Data not distributed.** Obtain the images from their providers: the Duke
  cohort from TCIA, the ODELIA cohorts from the ODELIA consortium. The prepared
  per-breast volumes are not public. The split files are in
  `examples/breast_mri/data_splits/`, but the script that made the partition is
  not. The image contains MediSwarm's preprocessing scripts for the TCIA download
  (`/MediSwarm/application/jobs/ODELIA_ternary_classification/app/scripts/preprocessing/`).
  Whether the files used here were made with them is not recorded.
* **Earlier baselines.** Before the matched baselines were trained, the
  single-site and centralized comparisons used node_A, node_B, node_C and pooled
  baselines, three runs each, trained with a different codebase (the
  `odelia_breast_mri` repository) and a different model configuration:
    * a DINOv2 ViT-S backbone with registers, loaded from Hugging Face, instead of
      DINOv2 ViT-S/14 without registers
    * one output with unweighted binary cross-entropy instead of three classes
      with class-weighted cross-entropy
    * AdamW at a learning rate of 1e-5 instead of 1e-6
    * their own training and scoring scripts

    Only their exported per-case predictions enter the statistics, and those
    exports are not public. The checkpoints of runs 2 and 3 of every earlier
    baseline arm are no longer available. Comparisons with these baselines, or
    with the ensemble built from them, also compare two model configurations.
    This is why the matched baselines were trained. `build_delong_report.py`
    stops without these exports, and `build_results_summary.py` and
    `build_nodec_analysis.py` read its output. `build_matched_baseline_report.py`
    does not need them.
* **Run records not in the repository.** `results/` and `workspaces/` are ignored
  by git, so the checkpoints, per-case predictions, logs and provenance files
  referred to on this page are not public. Neither are the scripts that started
  the clients and called the scorer. What they did is described above.
* **Unpinned backbone code.** DINOv2 is fetched at run time from a branch that can
  change (see [Software](#software)).
* **Incomplete provenance for early runs.** The runtime image of repetitions 1 and
  2 was identified after the fact, and the image of the web-interface run and the
  ablation was not recorded (see [Recorded runs](#recorded-runs)).
