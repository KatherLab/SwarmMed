---
icon: material/rocket-launch-outline
title: Getting started
description: The short path from choosing site roles to running a first SwarmMed study.
---

# Getting started

This page is the shortest path from an empty host to a running study. It is for anyone who sets up SwarmMed for the first time. Each step links to the page with the details.

## :material-account-group-outline: 1. Choose the roles { #1-choose-the-roles }

A study has three kinds of participants. Agree on them before you install anything.

| Role | What it does | What it needs |
|---|---|---|
| Coordinating site | Runs SwarmMedHub and the FL server, creates the network and hands the startup package to the other sites. It trains too, unless the network is created without a local client. | Linux, Docker, an address that every site can reach |
| Training sites | Run SwarmMedHub and an FL client that trains on the site's own data. | Linux, Docker and the compute the model needs, often an NVIDIA GPU |
| Users | Create projects, import data and start training in the web interface. | Any operating system with a current browser |

Before the study starts, read these pages:

* [Operating systems](operating-systems.md) and [Hardware](hardware.md) for what each host needs.
* [Networking](networking.md) for the address and ports the coordinating site provides and the settings each training site needs.
* [Threat model](threat-model.md). In the default configuration the coordinating site can read model updates, and every site receives every participant's keys.

## :material-download: 2. Install SwarmMed { #2-install-swarmmed }

Follow [Installation](installation.md) on every host that runs SwarmMedHub. It installs the SwarmMedHub web interface and the `swarmed` CLI, which runs inside the web interface's application container.

## :material-code-braces: 3. Adapt your code { #3-adapt-your-code }

SwarmMed trains code that follows a shared project contract. Start from one of the [Templates](templates.md) for your kind of data, or follow [Bring your own task](bring-your-own-task.md) to adapt existing code. The [Code bundle reference](code-bundle-reference.md) describes every script of a project: data validation, visualization, training, results analysis and explanations. [Build a task](build-a-task.md) gives an overview.

## :material-play-circle-outline: 4. Run a study { #4-run-a-study }

Run the study from the [Web interface](web-interface.md) or the [CLI](cli.md). A study across several sites also needs settings that the web interface does not offer, such as client-only mode at the training sites. [Networking](networking.md) describes them, and [Run a study](run-a-study.md) gives an overview. The [Breast MRI worked example](breast-mri-worked-example.md) lists every command of a three-site run.

## :material-laptop: First local test run { #first-local-test-run }

To try SwarmMed on one computer before you involve other sites, run a local test network. It starts the FL server and two training sites as containers on the same host and needs no overlay network. These steps repeat the [video walkthrough](index.md#video-walkthrough) with the tabular heart-disease template. They take about 30 minutes, most of it for building the images.

### 1. Install and start the platform

When `make env` asks, set `SWARMMEDHUB_OVERLAY=none` and keep the `localhost` entries in `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`.

```bash
git clone https://github.com/KatherLab/SwarmMed.git
cd SwarmMed
make install
make env
make start
make superuser
```

Open `https://localhost:5085` and sign in with the superuser. Expect a certificate warning until you [trust the internal root CA](installation.md#5-trusting-the-internal-root-ca).

!!! note "On macOS with Docker Desktop"
    Share the repository folder under **Settings → Resources → File sharing** and give Docker Desktop enough memory. The test on a Mac used 12 GB ([Troubleshooting](troubleshooting.md#macos-with-docker-desktop)).

### 2. Prepare the data

From the repository directory, download the UCI Heart Disease files and write one folder per hospital:

```bash
uv run python examples/tabular_heart_disease/prepare_data.py --download \
  --raw-dir tmp/heart_disease/raw --out tmp/heart_disease/local-test --layout local-test
```

The script checks every downloaded file against its expected checksum, then checks the case counts and test sets against the expected values. It writes `fl-client-1` to `fl-client-4` under `tmp/heart_disease/local-test`.

### 3. Run the study in the web interface

| Step | Where | What to select or enter |
|---|---|---|
| Create a project | **Project → Add New Project** | From `examples/tabular_heart_disease/`: `training.py` under **Select individual files**, and `requirements.txt`, `validation.py`, `visualization.py`, `results_visualization.py` and `explainability.py` in their fields. Then **Save Project** and **Set**. |
| Import data | **Data → Import Data** | Destination folder `(root)`. Select the folder `tmp/heart_disease/local-test/fl-client-1` and click **Import**. Repeat for `fl-client-2`, `-3` and `-4`. Select the `fl-client-k` folders themselves, not `local-test/`, or no client finds its data. |
| Check the data | **Data** | **Start Validation**, then **Generate Plots**. Expect a warning for `fl-client-4`, which has only 8 patients without disease. |
| Create the network | **Network → Add New Network** | Title, description, **Test in local environment**, **Create Network**. Then **Set as Current**. |
| Start the network | **Network** | **Start Network**. Wait until the status is **Running**. The first start takes a few minutes while the runtime image is prepared. |
| Train | **Training** | **Start Training**. The run takes under a minute. |
| Results | **Results** | **Sync Results**, select the job, **Run Visualization**, **Run Explainability**. |
| Finish | **Network** | **Stop Network**. |

A local test network created in the web interface has two training sites, so only `fl-client-1` and `fl-client-2` train. To train all four hospitals, create the network with the CLI and `--clients 4` ([template README](https://github.com/KatherLab/SwarmMed/blob/main/examples/tabular_heart_disease/README.md#run-it)). [Web interface](web-interface.md) describes every page in detail.
