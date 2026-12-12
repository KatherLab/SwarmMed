---
icon: material/home
title: SwarmMed documentation
description: Documentation for SwarmMed 1.0.6, the SwarmMedHub web interface and the swarmed CLI.
---

# SwarmMed documentation

!!! warning "Research use only"
    This software is intended for research purposes only and is **not** a medical device. It has not been cleared or approved by any regulatory authority (e.g., FDA, EMA) for clinical use. The developers and contributors take no responsibility or liability for any clinical decisions made based on results obtained from this software.

SwarmMed is a platform for **decentralized (swarm) learning** on biomedical data. It allows multiple parties to **collaboratively train** machine learning models **without sharing sensitive data**. SwarmMed consists of the **SwarmMedHub** web interface and the **`swarmed`** command-line interface and runs the training on NVIDIA FLARE.

## :material-star-outline: Key features { #key-features }

<div class="grid cards" markdown>

-   :material-hub-outline:{ .lg .middle } __Data stay at each site__

    ---

    Each hospital trains on its own data and shares only model parameters. In every round a randomly drawn site combines the updates, so no site holds the aggregation role.

    [:octicons-arrow-right-24: Concepts](concepts.md)

-   :material-gesture-tap-button:{ .lg .middle } __No command line needed__

    ---

    Clinicians and data stewards run a whole study in the SwarmMedHub web interface, from checking the local data in a sandbox to training and reviewing results. Engineers script the same steps with the `swarmed` CLI.

    [:octicons-arrow-right-24: Run a study](run-a-study.md)

-   :material-puzzle-outline:{ .lg .middle } __Templates for many data types__

    ---

    Start from a ready-made project for tabular records, intensive-care data, ECG, heart sounds or sleep EEG, or bring your own PyTorch, TensorFlow or scikit-learn code.

    [:octicons-arrow-right-24: Build a task](build-a-task.md)

-   :material-magnify-scan:{ .lg .middle } __Explainable results__

    ---

    Each site reviews per-case explanations of the final model, such as Grad-CAM and occlusion maps, on its own data. Clinicians can record their own read before the model output is shown.

    [:octicons-arrow-right-24: Explainability](explainability.md)

-   :material-lan:{ .lg .middle } __Works inside hospital networks__

    ---

    Participating sites need only outbound connections and no public IP. Connect them through NetBird or the VPN and firewall rules you already have. If the coordinating server fails, a standby site can take over and the run resumes from the last completed round.

    [:octicons-arrow-right-24: Networking](networking.md)

    [:octicons-arrow-right-24: Server failover](server-failover.md)

-   :material-shield-lock-outline:{ .lg .middle } __Open source with reviewable security__

    ---

    Released under the Apache License 2.0. Certificates for each study, encrypted connections and storage, optional two-factor login and an audit log. The threat model states openly what the platform protects and what it does not.

    [:octicons-arrow-right-24: Security](security.md)

    [:octicons-arrow-right-24: GitHub](https://github.com/KatherLab/SwarmMed)

</div>

<div class="button-row" markdown>

[Get started](getting-started.md){ .md-button .md-button--primary }
[Troubleshooting](troubleshooting.md){ .md-button }

</div>

## :material-play-circle-outline: Video walkthrough { #video-walkthrough }

Watch a complete study in the SwarmMedHub web interface: create a project, import and check data, set up a network, train a model across sites, and review the results and per-case explanations. The video starts with a short introduction to swarm learning and runs about five minutes.

<div class="video-wrapper" markdown="0">
  <video controls preload="metadata" width="100%" poster="assets/walkthrough/poster.png">
    <source src="assets/walkthrough/swarmmedhub-walkthrough.mp4" type="video/mp4">
    Your browser cannot play this video. <a href="assets/walkthrough/swarmmedhub-walkthrough.mp4">Download the walkthrough (MP4)</a>.
  </video>
</div>

The video uses a local test network, with two training sites as containers on one computer, and the [tabular template](templates.md). In a study across several hospitals the steps in the web interface are the same. Only the network setup differs ([Networking](networking.md)). Waiting times are shortened.

??? info "Chapters"

    | Time | Step |
    |---|---|
    | 0:06 | Introduction to swarm learning and SwarmMed |
    | 0:57 | The example data and the local test network |
    | 1:03 | Sign in |
    | 1:17 | Create a project |
    | 1:55 | Import data |
    | 2:19 | Check the data |
    | 2:46 | Create the network |
    | 3:15 | Start the network |
    | 3:34 | Train |
    | 4:08 | Results |
    | 4:33 | Explain |
    | 4:55 | Finish |
    | 5:10 | Get started |

## :material-layers-outline: Supported frameworks { #supported-frameworks }

SwarmMed is framework-agnostic and provides a built-in adapter for all major machine learning libraries:

- **PyTorch** & **PyTorch Lightning**
- **TensorFlow** & **Keras**
- **Scikit-learn**
- **Hugging Face Transformers**
- **MONAI**

The adapter exchanges model weights as NumPy arrays, so the exchange does not depend on the library. PyTorch has been tested end to end. The other examples are starting points.

## :material-help-circle-outline: Getting help { #getting-help }

Routine installation and runtime errors are covered in
[Troubleshooting](troubleshooting.md). If that does not help, open an issue at
<https://github.com/KatherLab/SwarmMed/issues> with the version, your system and
the relevant log lines. Do not include secrets or patient data.

## :material-frequently-asked-questions: FAQ { #faq }

### What is SwarmMed?

SwarmMed is a platform for decentralized learning on biomedical data. It combines the SwarmMedHub web interface with the `swarmed` command-line interface. Both work on the same projects, data, networks and results, so a team can use either.

### What kinds of data can SwarmMed train on?

Any data that a Python training script can read. Each site registers its files in SwarmMedHub, the project's `training.py` reads them through the data adapter, and the sites exchange only model weights. The [templates](templates.md) cover tabular clinical data, intensive-care records, ECG, heart sounds and sleep EEG, and the [worked example](breast-mri-worked-example.md) uses 3D breast MRI.

Imported files need an extension listed in `ALLOWED_EXTENSIONS`. The default covers tables (CSV, TSV, Parquet), arrays (NumPy, HDF5), DICOM, NIfTI, common image formats, WAV and FLAC audio, EDF and BDF recordings, WFDB records and MATLAB files. If your `.env` was created with an earlier version, it may hold an older list. Add `.wav,.flac,.edf,.bdf,.dat,.hea,.mat,.tsv` to it to import these files.

### How does swarm learning work?

Each site trains the current model on its own data and shares only the resulting model parameters. In each round one site, drawn at random, averages the sites' updates into the next model. In SwarmMed every update is relayed through the coordinating FL server, which can read it in the default configuration. Sharing parameters reduces data movement, but it does not by itself make a collaboration private. See the [threat model](threat-model.md).

### How has SwarmMed been validated?

SwarmMed has so far been tested with public datasets. The main test is the breast MRI worked example. The public Duke cohort was split by patient across three GPU workstations in one institution, with the FL server on a fourth machine, and the swarm model was compared with centralized training, local training at each site, and an ensemble of the local models. The comparison also includes a run started from the web interface and a control run with scrambled labels. [Breast MRI worked example](breast-mri-worked-example.md) describes these runs and how to repeat them.

To test SwarmMed beyond one institution, the team installed it at three hospitals of the ODELIA consortium. Each hospital connected to a coordinating server over the consortium's VPN, without opening inbound ports. An ECG model and the breast MRI example both trained to completion across the hospitals. A run was also stopped at one hospital and then resumed from a checkpoint. [Deployment across three hospitals](deployment-across-three-hospitals.md) describes the setup and the problems found.

Each [template](templates.md) for other kinds of data, such as tabular records, ECG, heart sounds and sleep EEG, trains to completion on a local test network. [Scalability benchmark](scalability-benchmark.md) reports test networks with up to 50 sites on a single host.

These tests show that the software works across machines and institutions. They do not validate a model for clinical use. They also do not cover the curation of a hospital's own patient data or day-to-day operation by hospital staff.

### What are the system requirements for SwarmMed?

Every host that runs the FL server or trains needs Linux, Docker Engine with the Compose plugin and, for imaging models such as the breast-MRI example, an NVIDIA GPU with the NVIDIA Container Toolkit. People who only use the web interface can use any operating system with a current browser. The web interface proposes this host's overlay address (NetBird or Tailscale) as the FL server's address. Any other IPv4 address that every site can reach can be entered instead. See [Installation](installation.md), [Operating systems](operating-systems.md), [Hardware](hardware.md) and [Networking](networking.md).

### How can I contribute to SwarmMed?

Contributions are welcome. [Contributing](contributing.md) explains how to report issues, propose changes and run the tests.
